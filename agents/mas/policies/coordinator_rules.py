"""Polityka koordynatora: rozwija komendy na ustawienia urządzeń i rozstrzyga konflikty propozycji.

expand() jest osobną funkcją, bo gdy koordynator nie działa, tej samej używa CommandAgent.
Sceny są w config/scenes.json, kroki zmian („cieplej” = +1 °C) i wartości domyślne w config/commands.json.
"""
import json
from functools import lru_cache
from pathlib import Path

from mas import messages as m
from mas.house import DEVICE_AGENT, DEVICES, ROOMS, split_actuator
from mas.safety import compatible

ROOT = Path(__file__).resolve().parents[3]

PRIORITY_NAMES = {"safety": "bezpieczeństwo", "command": "komenda", "comfort": "komfort",
                  "energy": "oszczędzanie energii"}


@lru_cache(maxsize=None)
def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_file(cfg, key):
    """Plik wskazany w config/agents.json (ścieżka względem katalogu projektu)."""
    return _load(ROOT / cfg["mas"][key])


def describe(actuator_id, value):
    """('light_salon', {"on": True, "brightness": 20}) -> 'światło 20%'."""
    kind, _ = split_actuator(actuator_id)
    if kind == "blinds":
        return f"rolety {value}%"
    if kind == "thermostat":
        return f"nastawa {value} °C"
    name, level = ("światło", "brightness") if kind == "light" else ("dźwięk", "volume")
    if not value.get("on", True):
        return f"{name} wyłączone" if kind == "light" else f"{name} wyłączony"
    return f"{name} {value[level]}%" if level in value else f"{name} bez zmiany poziomu, włączone"


def valid_intent(intent, scenes):
    """Czy intencja ma kształt z umowy (3.2). Zakres wartości sprawdza później walidator."""
    if not isinstance(intent, dict):
        return False
    kind, rooms = intent.get("intent"), intent.get("rooms")
    if kind == "scene":
        return intent.get("scene") in scenes and (intent.get("room") is None or intent["room"] in ROOMS)
    if not isinstance(rooms, list) or not rooms or not all(r in ROOMS for r in rooms):
        return False
    if kind == "release":
        return True
    if intent.get("device") not in DEVICES:
        return False
    if kind == "adjust":
        return isinstance(intent.get("delta"), (int, float)) and not isinstance(intent["delta"], bool)
    return kind == "set" and "value" in intent


def intent_rooms(intent, scenes):
    """Pokoje, których dotyczy intencja. Scena całego domu albo bez pokoju = wszystkie."""
    if intent["intent"] != "scene":
        return intent["rooms"]
    if intent.get("room") is None or scenes[intent["scene"]]["scope"] == "house":
        return list(ROOMS)
    return [intent["room"]]


# ------------------------------------------------------------------ komenda -> ustawienia

def expand(intents, beliefs, cfg):
    """Intencje -> [{actuator_id, value, priority, ttl_ticks, reason, scene}]. Urządzenia, których nie ma
    w pokoju, i urządzenia zablokowane są pominięte. Późniejsza intencja wygrywa z wcześniejszą."""
    scenes = load_file(cfg, "scenes_file")
    devices = beliefs.get("devices", {})
    actions = {}
    for intent in intents:
        for room in intent_rooms(intent, scenes):
            if intent["intent"] == "scene":
                new = _scene_actions(intent["scene"], scenes[intent["scene"]], room, devices)
            elif intent["intent"] in ("set", "adjust"):
                new = _device_action(intent, room, devices, actions, cfg)
            else:
                new = []            # release: ustalenia kasuje koordynator, automat wraca do pracy sam
            actions.update({a["actuator_id"]: a for a in new})
    return list(actions.values())


def _stuck(devices, actuator_id):
    return devices.get(actuator_id, {}).get("status") == "stuck"


def _scene_actions(name, scene, room, devices):
    settings = {d: v for d, v in scene["settings"].items() if room in DEVICES[d]}
    notes = {}
    for broken, changes in scene.get("if_stuck", {}).items():
        if broken in settings and _stuck(devices, f"{broken}_{room}"):
            for device, value in changes.items():       # np. rolety nie działają, więc światło ciemniej
                if device in settings:
                    settings[device], notes[device] = value, f" (urządzenie {broken}_{room} jest zablokowane)"
    out = []
    for device, value in settings.items():
        actuator_id = f"{device}_{room}"
        if not _stuck(devices, actuator_id):
            out.append({"actuator_id": actuator_id, "value": value, "priority": scene["priority"],
                        "ttl_ticks": scene["ttl_ticks"], "scene": name,
                        "reason": f"scena {name}: {describe(actuator_id, value)}{notes.get(device, '')}"})
    return out


def _device_action(intent, room, devices, actions, cfg):
    kind = intent["device"]
    actuator_id = f"{kind}_{room}"
    if room not in DEVICES[kind] or _stuck(devices, actuator_id):
        return []
    spec = load_file(cfg, "commands_file")["devices"][kind]
    earlier = actions.get(actuator_id, devices.get(actuator_id, {})).get("value")
    if intent["intent"] == "adjust":
        if not intent["delta"] and earlier is None:
            return []               # „zostaw rolety”, a nie wiemy, gdzie są: lepiej ich nie ruszać
        value = _adjusted(kind, earlier, intent["delta"], spec)
    else:
        value = intent["value"]
        if kind == "audio" and isinstance(value, dict) and value.get("on") and "volume" not in value \
                and not _level(kind, earlier):
            value = {**value, "volume": spec["default"]}   # włączony głośnik z głośnością 0 nic by nie dał
    shown = value if isinstance(value, dict) or kind in ("blinds", "thermostat") else {}
    return [{"actuator_id": actuator_id, "value": value, "priority": "command", "scene": None,
             "ttl_ticks": intent.get("ttl_ticks") or cfg["mas"]["coordinator"]["claim_ttl_ticks"]["command"],
             "reason": f"komenda: {describe(actuator_id, shown)}"}]


def _level(kind, value):
    """Poziom urządzenia jako liczba (jasność, głośność, położenie, nastawa) albo None, gdy nieznany."""
    if kind in ("blinds", "thermostat"):
        return value
    if not isinstance(value, dict):
        return None
    if value.get("on") is False:
        return 0
    return value.get("brightness" if kind == "light" else "volume")


def _adjusted(kind, current, delta, spec):
    """Zmiana względem obecnego stanu, przycięta do zakresu. Wyłączone urządzenie zostaje wyłączone,
    gdy ma być słabiej („ciemniej” przy zgaszonym świetle)."""
    level = _level(kind, current)
    if level is None:
        level = spec["default"]
    if kind in ("light", "audio") and level == 0 and delta <= 0:
        return {"on": False}
    low, high = spec["range"]
    value = round(min(high, max(low, level + delta)), 1 if kind == "thermostat" else 0)
    value = int(value) if value == int(value) else value
    if kind == "light":
        return {"on": True, "brightness": value}
    if kind == "audio":
        return {"on": True, "volume": value}
    return value


def settings_by_agent(actions):
    """Akcje pogrupowane po agencie urządzeń: {agent_id: [akcje w kształcie wiadomości settings]}."""
    fields = ("actuator_id", "value", "priority", "ttl_ticks", "reason")
    groups = {}
    for a in actions:
        agent_id = DEVICE_AGENT[split_actuator(a["actuator_id"])[0]]
        groups.setdefault(agent_id, []).append({f: a[f] for f in fields})
    return groups


def common_scene(actions):
    """Nazwa sceny, gdy wszystkie akcje do niej należą, inaczej None."""
    names = {a.get("scene") for a in actions}
    return names.pop() if len(names) == 1 else None


# ------------------------------------------------------------------ decyzja koordynatora

class CoordinatorRules:
    def __init__(self, cfg):
        self.cfg = cfg

    def decide(self, beliefs):
        if beliefs["command"]:
            return self._command(beliefs)
        return self._proposals(beliefs)

    def _command(self, beliefs):
        intents, devices = beliefs["command"]["intents"], beliefs["devices"]
        actions = expand(intents, beliefs, self.cfg)
        done = {a["actuator_id"] for a in actions}
        rejections = []
        scenes = load_file(self.cfg, "scenes_file")
        for intent in intents:                       # dlaczego czegoś z komendy nie będzie
            if intent["intent"] == "release":
                continue
            kinds = scenes[intent["scene"]]["settings"] if intent["intent"] == "scene" else [intent["device"]]
            rooms = intent_rooms(intent, scenes)
            for kind in kinds:
                here = [r for r in rooms if r in DEVICES[kind]]
                missing = rooms if not here and intent["intent"] != "scene" else []
                rejections += [{"actuator_id": f"{kind}_{r}", "reason": "w tym pokoju nie ma takiego urządzenia"}
                               for r in missing]
                rejections += [{"actuator_id": f"{kind}_{r}", "reason": "urządzenie jest zablokowane"}
                               for r in here if f"{kind}_{r}" not in done and _stuck(devices, f"{kind}_{r}")]
        return {"actions": actions, "rejections": rejections}

    def _proposals(self, beliefs):
        best = {}                                    # actuator -> najsilniejsza propozycja, przy równych pierwsza
        for p in beliefs["proposals"]:
            current = best.get(p["actuator_id"])
            if current is None or m.stronger(p["priority"], current["priority"]):
                best[p["actuator_id"]] = p
        actions, rejections = [], []
        for actuator_id, p in best.items():
            claim = beliefs["claims"].get(actuator_id)
            if claim and m.stronger(claim["priority"], p["priority"]) and not compatible(claim["value"], p["value"]):
                rejections.append({"actuator_id": actuator_id, "reason": why_rejected(claim, p["priority"])})
            else:
                actions.append({"actuator_id": actuator_id, "value": p["value"], "reason": p["reason"]})
        return {"actions": actions, "rejections": rejections}


def why_rejected(claim, priority):
    """'komenda (scena MOVIE) jest ważniejsza niż komfort'."""
    ending = "y" if claim["priority"] == "comfort" else "e" if claim["priority"] in ("safety", "energy") else "a"
    name = PRIORITY_NAMES[claim["priority"]]
    source = f" ({claim['source']})" if claim["source"] != name else ""  # po restarcie znamy samo „komenda”
    return (f"{name}{source} jest ważniejsz{ending} "
            f"niż {PRIORITY_NAMES[priority]}")


def make(role, cfg):
    return CoordinatorRules(cfg)
