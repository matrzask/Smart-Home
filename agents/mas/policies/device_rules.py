"""Reguły czterech agentów urządzeń: czego agent chce w swoich pokojach.

decide(beliefs) -> {"actions": [{"actuator_id", "value", "priority", "reason"}]}, gdzie beliefs to
  {"tick", "sim_time", "minute": minuta doby,
   "rooms": {pokój: room_state + "window_open_ticks"},     tryb UNKNOWN, gdy o pokoju nic pewnego nie wiemy
   "devices": {actuator_id: {"value": obecna wartość albo None, "status": "ok" / "stuck" / "rejected"}}}

Reguły mówią tylko, czego agent chce. O zgodę koordynatora, terminy i awarie dba device_agent.py.
Wartość zgodna z obecnym stanem urządzenia nie jest akcją. Dla każdego pokoju działa pierwsza pasująca reguła.
"""
from mas.base import in_window
from mas.house import DEVICES, HALL

IN_USE = ("OCCUPIED", "MOVIE")  # ktoś jest i nie śpi


def make(role, cfg):
    return {"heating_agent": HeatingRules, "light_agent": LightRules,
            "blinds_agent": BlindsRules, "audio_agent": AudioRules}[role](cfg)


def number(x, digits=1):
    """21.46 -> '21,5', 22.0 -> '22'."""
    return f"{round(x, digits):g}".replace(".", ",")


class DeviceRules:
    kind = None     # rodzaj aktuatora (house.DEVICES)
    section = None  # sekcja configu w "mas"

    def __init__(self, cfg):
        self.mas = cfg["mas"]
        self.p = cfg["mas"][self.section]

    def decide(self, beliefs):
        actions = []
        for room_id in DEVICES[self.kind]:
            room = beliefs["rooms"].get(room_id)
            if room is None:
                continue  # początek przebiegu: agent pokoju jeszcze się nie odezwał
            actuator_id = f"{self.kind}_{room_id}"
            current = beliefs["devices"].get(actuator_id, {}).get("value")
            wanted = self.rule(room_id, room, current, beliefs)
            if wanted:
                value, priority, reason = wanted
                actions.append({"actuator_id": actuator_id, "value": value, "priority": priority, "reason": reason})
        return {"actions": actions}

    def rule(self, room_id, room, current, beliefs):
        """(wartość, priorytet, uzasadnienie) albo None, gdy nic nie trzeba zmieniać."""
        raise NotImplementedError


class HeatingRules(DeviceRules):
    kind, section = "thermostat", "heating"

    def rule(self, room_id, room, current, beliefs):
        wanted = self.target(room, beliefs)
        reliable = room["temp_status"] == "ok" and room["temp_c"] is not None
        if reliable and room["temp_c"] < self.p["frost_below_c"]:
            # max: gdy ktoś jest w pokoju, komfort i tak chce więcej niż ochrona przed wychłodzeniem
            value = max(self.p["frost_setpoint_c"], wanted[0] if wanted else 0)
            wanted = value, "safety", f"wychłodzony pokój: {number(room['temp_c'])} °C"
        if not wanted or (current is not None and abs(wanted[0] - current) < self.p["min_change_c"]):
            return None
        return wanted

    def target(self, room, beliefs):
        p, mode = self.p, room["mode"]
        period = next(name for name, (start, end) in p["periods"].items()
                      if in_window(beliefs["minute"], start, end))
        comfort = p["comfort_c"][period]
        if room["window_open"] and room["window_open_ticks"] >= p["window_open_after_ticks"]:
            return p["window_open_c"], "energy", f"okno otwarte od {room['window_open_ticks']} min"
        if mode == "UNKNOWN":
            return p["unknown_c"], "comfort", "nie wiadomo, czy ktoś jest, więc bez oszczędzania"
        if mode == "NIGHT":
            if period == "night":
                return p["bedroom_night_c"], "comfort", "noc, ktoś śpi"
            # Dziecko zasypia przed 22:00, a wstaje po 6:00. Wtedy nadal woli temperaturę zbliżoną do wieczornej.
            return (max(p["bedroom_night_c"], p["comfort_c"]["evening"] - 1), "comfort",
                    "ktoś śpi, ale to jeszcze nie pora nocnej temperatury")
        if mode in IN_USE:
            return comfort, "comfort", "ktoś jest w pokoju"
        # Dom jest pusty, gdy puste są wszystkie pokoje oprócz korytarza: tam nikt nie przebywa,
        # a każdy fałszywy alarm czujnika odkładałby oszczędzanie o kolejne pół godziny.
        others = [r for room_id, r in beliefs["rooms"].items() if room_id != HALL]
        house_empty = min(r["empty_ticks"] if r["mode"] == "EMPTY" else 0 for r in others)
        if house_empty >= p["house_empty_after_ticks"]:
            return p["house_empty_c"], "energy", f"cały dom pusty od {house_empty} min"
        if room["empty_ticks"] >= p["room_empty_after_ticks"]:
            # w nocy pusty pokój nie może być grzany mocniej niż zajęty
            return min(p["room_empty_c"], comfort), "energy", f"pokój pusty od {room['empty_ticks']} min"
        return None


class LightRules(DeviceRules):
    kind, section = "light", "light"

    def rule(self, room_id, room, current, beliefs):
        p, mode, empty_ticks = self.p, room["mode"], room["empty_ticks"]
        on = bool(current and current["on"])
        brightness = current.get("brightness", 0) if on else 0
        if room_id == HALL and in_window(beliefs["minute"], p["hall_night"]["from"], p["hall_night"]["to"]):
            night = p["hall_night"]
            if mode == "OCCUPIED" and brightness < night["brightness"]:
                return {"on": True, "brightness": night["brightness"]}, "safety", "ktoś idzie nocą przez korytarz"
            if mode == "EMPTY" and empty_ticks >= night["off_after_ticks"] and on:
                return {"on": False}, "energy", f"nikogo w korytarzu od {empty_ticks} min"
            return None
        if mode == "EMPTY":
            if on and empty_ticks >= p["empty_after_ticks"]:
                return {"on": False}, "energy", f"pokój pusty od {empty_ticks} min"
        elif mode == "NIGHT":
            if on:
                return {"on": False}, "energy", "noc, ktoś śpi przy zapalonym świetle"
        elif mode in IN_USE and room_id != HALL:  # przejście przez korytarz trwa krócej niż reakcja agenta
            dark = room["lux_status"] == "ok" and room["lux"] is not None and room["lux"] < p["dark_below_lux"]
            # W trakcie filmu lampa świeci słabo celowo. Agent i tak to zgłasza, a rozstrzyga koordynator.
            # Poza filmem nie podbijamy lampy, którą ktoś przyciemnił.
            if dark and brightness < p["comfort_brightness"] and (mode == "MOVIE" or not on):
                return ({"on": True, "brightness": p["comfort_brightness"]}, "comfort",
                        f"ktoś jest, a jest ciemno ({number(room['lux'], 0)} lx)")
        return None


class BlindsRules(DeviceRules):
    kind, section = "blinds", "blinds"

    def rule(self, room_id, room, current, beliefs):
        p = self.p
        if not in_window(beliefs["minute"], p["open_from"], p["close_from"]):
            wanted = 0, "comfort", "wieczór i noc: rolety opuszczone"
        else:
            # Już przysłonięte okno odsłaniamy dopiero po wyraźnym ochłodzeniu, żeby rolety nie jeździły co 5 minut.
            limit = p["overheat_above_c"]
            if current == p["overheat_position"]:
                limit -= self.mas["beliefs"]["inform_temp_change_c"]
            if room["temp_status"] == "ok" and room["temp_c"] is not None and room["temp_c"] > limit:
                wanted = p["overheat_position"], "comfort", f"za ciepło: {number(room['temp_c'])} °C"
            elif room["mode"] == "NIGHT":
                return None  # ktoś jeszcze śpi
            else:
                wanted = 100, "comfort", "dzień: światło z okna zamiast lampy"
        return None if wanted[0] == current else wanted


class AudioRules(DeviceRules):
    kind, section = "audio", "audio"

    def rule(self, room_id, room, current, beliefs):
        if (current and current["on"] and room["mode"] == "EMPTY"
                and room["empty_ticks"] >= self.p["empty_after_ticks"]):
            return {"on": False}, "energy", f"nikt nie słucha, pokój pusty od {room['empty_ticks']} min"
        return None
