"""Walidator akcji: ostatnia kontrola przed wysłaniem rozkazu do symulatora.

Jest deterministyczny i nic nie pamięta: wynik zależy tylko od akcji i kontekstu ctx. Dzięki temu te same
zasady obowiązują reguły (faza 3) i odpowiedź LLM (faza 4).

Kolejność sprawdzania (pierwszy błąd daje kod w postaci <kod>:<czego dotyczy>):
  1. wymagane pola (missing_field),
  2. czy takie urządzenie jest w domu (unknown_actuator, unknown_room, no_such_device),
  3. typy (invalid_value),
  4. zakresy (out_of_range),
  5. wiek decyzji (stale_decision:tick),
  6. priorytety (priority_conflict:<priorytet ustalenia>),
  7. bezpieczeństwo domu (unsafe:<zasada>).
Kody z punktów 1-4 są takie same jak w symulatorze (contracts/api.md).
"""
import re

from mas import messages as m
from mas.house import DEVICES, ROOMS, split_actuator

REQUIRED = ("actuator_id", "reason", "value", "priority", "tick")
# nazwa pola w kodzie błędu, gdy value jest samą liczbą
SCALAR_FIELD = {"blinds": "position", "thermostat": "setpoint"}
OBJECT_FIELDS = {"light": ("on", "brightness", "color"), "audio": ("on", "volume", "scene")}
AUDIO_SCENES = ("music", "movie", "news", "off")
COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
PERCENT = (0, 100)
IN_USE = ("OCCUPIED", "MOVIE")  # tryby, w których ktoś jest w pokoju i nie śpi


class _Rejected(Exception):
    pass


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _effect(value):
    """Wartość w postaci do porównań. Jasność albo głośność 0 znaczy to samo co wyłączone,
    a przy wyłączonym urządzeniu reszta pól nie ma znaczenia."""
    if not isinstance(value, dict):
        return {"value": value}
    if value.get("on") is False or value.get("brightness") == 0 or value.get("volume") == 0:
        return {"on": False}
    return value


def compatible(a, b):
    """Czy dwie wartości tego samego urządzenia da się pogodzić. Porównujemy tylko pola obecne w obu:
    ustalenie {"on": true} nie mówi nic o jasności, więc {"on": true, "brightness": 70} go nie łamie."""
    a, b = _effect(a), _effect(b)
    return all(a[key] == b[key] for key in a.keys() & b.keys())


def respects(claim, value):
    """Czy wartość nie łamie ustalenia. Ustalenie bezpieczeństwa dla światła (np. nocne 20% w korytarzu)
    to najmniejsza jasność: jaśniej wolno, więc domownik może poprosić o mocniejsze światło."""
    rule = claim["value"]
    if claim["priority"] == "safety" and isinstance(rule, dict) and rule.get("on") \
            and isinstance(value, dict) and value.get("on") is not False and value.get("brightness") != 0:
        return value.get("brightness", rule.get("brightness", 0)) >= rule.get("brightness", 0)
    return compatible(rule, value)


def turns_off(value):
    return _effect(value) == {"on": False}


class SafetyValidator:
    def __init__(self, cfg):
        self.p = cfg["mas"]["safety"]
        self.ranges = {"position": PERCENT, "brightness": PERCENT, "volume": PERCENT,
                       "setpoint": tuple(self.p["thermostat_c"])}

    def check_action(self, action, ctx):
        """action: {actuator_id, value, priority, reason, tick}
        ctx: {"now": krok, "claims": {actuator_id: ustalenie}, "rooms": {pokój: room_state}}
        Zwraca (True, "ok") albo (False, kod)."""
        try:
            self._check_fields(action)
            kind, room = self._check_device(action["actuator_id"])
            self._check_types(kind, action)
            self._check_range(kind, action["value"])
            age = ctx["now"] - action["tick"]
            if age > self.p["max_decision_age_ticks"]:
                raise _Rejected("stale_decision:tick")
            if -age > self.p["max_decision_age_ticks"]:  # krok do przodu zdarza się, gdy zginie or/clock
                raise _Rejected("invalid_value:tick")
            self._check_priority(action, ctx)
            self._check_home(kind, action, ctx["rooms"].get(room) or {})
        except _Rejected as e:
            return False, str(e)
        return True, "ok"

    def check_proposal(self, data, ctx):
        """Cały obiekt {"actions": [...]} od polityki. Zwraca (dobre akcje, [(akcja, kod)])."""
        if not isinstance(data, dict):
            return [], [(data, "invalid_json")]
        if data.get("actions") is None:
            return [], [(data, "missing_field:actions")]
        if not isinstance(data["actions"], list):
            return [], [(data, "invalid_value:actions")]
        good, bad, seen = [], [], []
        for action in data["actions"]:
            ok, code = self.check_action(action, ctx)
            if isinstance(action, dict) and action.get("actuator_id") is not None:
                # dwa polecenia dla jednego urządzenia są sprzeczne, liczy się pierwsze
                if action["actuator_id"] in seen:
                    ok, code = False, "invalid_value:duplicate"
                seen.append(action["actuator_id"])
            if ok:
                good.append(action)
            else:
                bad.append((action, code))
        return good, bad

    def clamp(self, actuator_id, value):
        """Wartość przycięta do dozwolonych zakresów (po odpowiedzi out_of_range z symulatora)."""
        kind = split_actuator(actuator_id)[0]

        def cut(field, x):
            if field not in self.ranges or not is_number(x):
                return x
            low, high = self.ranges[field]
            return min(max(x, low), high)
        if isinstance(value, dict):
            return {key: cut(key, x) for key, x in value.items()}
        return cut(SCALAR_FIELD.get(kind), value)

    # --- kolejne etapy ---

    @staticmethod
    def _check_fields(action):
        if not isinstance(action, dict):
            raise _Rejected("invalid_value:action")
        for field in REQUIRED:  # brak, null i pusty napis traktujemy tak samo, jak symulator
            x = action.get(field)
            if x is None or (isinstance(x, str) and not x.strip()):
                raise _Rejected(f"missing_field:{field}")
        for field in ("actuator_id", "reason"):
            if not isinstance(action[field], str):
                raise _Rejected(f"invalid_value:{field}")
        if action["priority"] not in m.PRIORITIES:
            raise _Rejected("invalid_value:priority")

    @staticmethod
    def _check_device(actuator_id):
        kind, room = split_actuator(actuator_id)
        if kind not in DEVICES:
            raise _Rejected(f"unknown_actuator:{kind}")
        if room not in ROOMS:
            raise _Rejected(f"unknown_room:{room}")
        if room not in DEVICES[kind]:
            raise _Rejected(f"no_such_device:{actuator_id}")
        return kind, room

    @staticmethod
    def _check_types(kind, action):
        value = action["value"]
        if kind in SCALAR_FIELD:
            if not is_number(value):
                raise _Rejected(f"invalid_value:{SCALAR_FIELD[kind]}")
        elif not isinstance(value, dict) or not value:
            raise _Rejected("invalid_value:value")
        else:
            for key, x in value.items():
                if key not in OBJECT_FIELDS[kind]:
                    ok = False
                elif key == "on":
                    ok = isinstance(x, bool)
                elif key == "color":
                    ok = isinstance(x, str) and bool(COLOR.fullmatch(x))
                elif key == "scene":
                    ok = x in AUDIO_SCENES
                else:
                    ok = is_number(x)
                if not ok:
                    raise _Rejected(f"invalid_value:{key}")
        if not isinstance(action["tick"], int) or isinstance(action["tick"], bool):
            raise _Rejected("invalid_value:tick")

    def _check_range(self, kind, value):
        fields = {SCALAR_FIELD[kind]: value} if kind in SCALAR_FIELD else value
        for key, x in fields.items():
            if key in self.ranges and not self.ranges[key][0] <= x <= self.ranges[key][1]:
                raise _Rejected(f"out_of_range:{key}")

    @staticmethod
    def _check_priority(action, ctx):
        claim = ctx["claims"].get(action["actuator_id"])
        if (claim and claim["until_tick"] >= ctx["now"] and m.stronger(claim["priority"], action["priority"])
                and not respects(claim, action["value"])):
            raise _Rejected(f"priority_conflict:{claim['priority']}")

    def _check_home(self, kind, action, room):
        mode, value, priority = room.get("mode"), action["value"], action["priority"]
        if kind == "light" and priority == "energy" and mode in IN_USE and turns_off(value):
            raise _Rejected("unsafe:light_off_occupied")
        if kind == "thermostat":
            # Przy otwartym oknie grzejemy ulicę, więc obniżka jest dozwolona także przy domownikach.
            if (priority == "energy" and mode in IN_USE + ("NIGHT",) and not room.get("window_open")
                    and value < self.p["occupied_min_c"]):
                raise _Rejected("unsafe:setpoint_occupied")
            if priority != "command" and mode == "NIGHT" and value > self.p["night_thermostat_max_c"]:
                raise _Rejected("unsafe:setpoint_night")
