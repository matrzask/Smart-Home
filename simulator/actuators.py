"""Aktuatory: walidacja i zastosowanie akcji agentów (sekcja 8 specyfikacji).

Kolejność sprawdzania (pierwszy błąd daje powód odrzucenia, w postaci <kod>:<czego dotyczy>):
  1. JSON (invalid_json, jedyny powód bez pola),
  2. rodzaj aktuatora, pokój, urządzenie w pokoju (unknown_actuator, unknown_room, no_such_device),
  3. wymagane pola agent_id, reason, value, tick (missing_field),
  4. typy: najpierw value, potem tick (invalid_value),
  5. zakres value (out_of_range),
  6. wiek rozkazu: tick z przyszłości (invalid_value:tick) albo za stary (stale_command:tick).
Dopiero potem liczy się stan urządzenia. Zablokowany aktuator (actuator_stuck) nie jest błędem rozkazu:
przyjmuje go bez skutku, a agent ma to wykryć sam z czujnika potwierdzenia.

Wiek jest na końcu, żeby błąd w treści był zawsze nazwany. Stary rozkaz z wartością poza zakresem
po odświeżeniu dalej byłby zły, więc agent powinien dowiedzieć się o zakresie.
"""
import json
import re

TYPES = ("light", "blinds", "thermostat", "audio")
DEVICE = {"blinds": "blinds", "thermostat": "thermostat", "audio": "speaker"}  # light jest w każdym pokoju
COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
SCENES = ("music", "movie", "news", "off")
# nazwa pola w powodzie odrzucenia, gdy value jest samą liczbą
SCALAR_FIELD = {"blinds": "position", "thermostat": "setpoint"}
OBJECT_FIELDS = {"light": ("on", "brightness", "color"), "audio": ("on", "volume", "scene")}
RANGES = {"position": (0, 100), "brightness": (0, 100), "volume": (0, 100), "setpoint": (16, 26)}


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


class Rejected(Exception):
    pass


def parse(raw):
    """raw: bajty z MQTT. Zwraca słownik albo rzuca Rejected('invalid_json')."""
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise Rejected("invalid_json")
    if not isinstance(payload, dict):  # poprawny JSON, ale nie obiekt (np. liczba): brak pól do sprawdzenia
        raise Rejected("invalid_json")
    return payload


def split_id(actuator_id, world):
    """'light_pokoj_dziecka' -> ('light', 'pokoj_dziecka')."""
    kind, _, room_id = actuator_id.partition("_")
    if kind not in TYPES:
        raise Rejected(f"unknown_actuator:{kind}")
    if room_id not in world.rooms:
        raise Rejected(f"unknown_room:{room_id}")
    if kind in DEVICE and not world.has_device(room_id, DEVICE[kind]):
        raise Rejected(f"no_such_device:{actuator_id}")
    return kind, room_id


def check_fields(payload):
    """Pola brakujące, null i puste ("  ") traktujemy tak samo."""
    for field in ("agent_id", "reason", "value", "tick"):
        x = payload.get(field)
        blank = isinstance(x, str) and not x.strip()
        if x is None or blank or (field in ("agent_id", "reason") and not isinstance(x, str)):
            raise Rejected(f"missing_field:{field}")


def check_types(kind, value):
    """Typ wartości. Dla light i audio można podać tylko część pól."""
    if kind in SCALAR_FIELD:
        if not is_number(value):
            raise Rejected(f"invalid_value:{SCALAR_FIELD[kind]}")
        return
    if not isinstance(value, dict) or not value:
        raise Rejected("invalid_value:value")
    for key, x in value.items():
        if key not in OBJECT_FIELDS[kind]:
            ok = False  # nieznane pole, np. {"glow": 5}
        elif key == "on":
            ok = isinstance(x, bool)
        elif key == "color":
            ok = isinstance(x, str) and bool(COLOR.fullmatch(x))
        elif key == "scene":
            ok = x in SCENES
        else:  # brightness, volume
            ok = is_number(x)
        if not ok:
            raise Rejected(f"invalid_value:{key}")


def check_range(kind, value):
    """Zakres liczb. Wołane po check_types, więc typy są już poprawne."""
    fields = {SCALAR_FIELD[kind]: value} if kind in SCALAR_FIELD else value
    for key, x in fields.items():
        if key in RANGES and not RANGES[key][0] <= x <= RANGES[key][1]:
            raise Rejected(f"out_of_range:{key}")


def check_age(sent, tick, max_age_ticks):
    """Rozkaz z przyszłości to błąd agenta (zły zegar). Za stary opiera się na nieaktualnym stanie domu."""
    if sent > tick:
        raise Rejected("invalid_value:tick")
    if tick - sent > max_age_ticks:
        raise Rejected("stale_command:tick")


def apply(world, kind, room_id, value):
    """Zmienia stan świata. Światło i audio od razu, rolety jadą do celu, termostat zmienia nastawę."""
    room = world.rooms[room_id]
    if kind == "light":
        room["lamp"].update(value)
    elif kind == "audio":
        room["audio"].update(value)
    elif kind == "blinds":
        room["blinds_target"] = value
    elif kind == "thermostat":
        room["setpoint_c"] = value


def request_tick(payload):
    """Pole tick z wiadomości agenta, jeśli jest liczbą całkowitą. Inaczej None."""
    sent = payload.get("tick") if payload else None
    return sent if isinstance(sent, int) and not isinstance(sent, bool) else None


def handle(world, faults, actuator_id, raw, tick, max_age_ticks):
    """Obsługa jednej akcji. Zwraca pola zdarzenia 'action' do logu.

    max_age_ticks: max_action_age_ticks z config/sim.json, starszy rozkaz jest odrzucany.
    """
    payload = None
    try:
        payload = parse(raw)
        kind, room_id = split_id(actuator_id, world)
        check_fields(payload)
        check_types(kind, payload["value"])
        sent_tick = request_tick(payload)
        if sent_tick is None:
            raise Rejected("invalid_value:tick")
        check_range(kind, payload["value"])
        check_age(sent_tick, tick, max_age_ticks)
        accepted, reason = True, "ok"
    except Rejected as e:
        accepted, reason = False, str(e)

    effective = False
    if accepted and not faults.actuator_stuck(actuator_id):  # zablokowany aktuator przyjmuje rozkaz bez skutku
        apply(world, kind, room_id, payload["value"])
        effective = True

    # opóźnienie: ile kroków po decyzji agenta (payload.tick) rozkaz został zastosowany
    sent_tick = request_tick(payload)
    latency = tick - sent_tick if sent_tick is not None else None
    return {
        "actuator": actuator_id,
        "payload": payload if payload is not None else {"_raw": raw.decode("utf-8", "replace")},
        "agent_id": payload.get("agent_id") if payload else None,
        "accepted": accepted,
        "reason": reason,
        "latency_ticks": latency,
        "effective": effective,
    }


def ack(result, tick, sim_time):
    """Odpowiedź dla agenta na or/actuators/<actuator_id>/ack.

    Bez pola effective: awarię aktuatora agent ma wykryć z czujników potwierdzeń, nie z odpowiedzi.
    """
    payload = result["payload"]
    return {
        "tick": tick,
        "sim_time": sim_time,
        "agent_id": result["agent_id"],
        "request_tick": request_tick(payload) if "_raw" not in payload else None,
        "accepted": result["accepted"],
        "reason": result["reason"],
    }
