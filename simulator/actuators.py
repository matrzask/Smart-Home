"""Aktuatory: walidacja i zastosowanie akcji agentów (sekcja 8 specyfikacji).

Kolejność sprawdzania (pierwszy błąd daje powód odrzucenia):
  1. JSON (invalid_json),
  2. typ aktuatora i pokój (unknown_actuator, unknown_room),
  3. czy urządzenie jest w pokoju (no_such_device),
  4. pola agent_id i reason (missing_field),
  5. wartość: typ (invalid_value), potem zakres (out_of_range).
"""
import json
import re

TYPES = ("light", "blinds", "thermostat", "audio")
DEVICE = {"blinds": "blinds", "thermostat": "thermostat", "audio": "speaker"}  # light jest w każdym pokoju
COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
SCENES = ("music", "movie", "news", "off")
SETPOINT_RANGE = (16, 26)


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
        raise Rejected("unknown_actuator")
    if room_id not in world.rooms:
        raise Rejected("unknown_room")
    if kind in DEVICE and not world.has_device(room_id, DEVICE[kind]):
        raise Rejected("no_such_device")
    return kind, room_id


def check_fields(payload):
    for field in ("agent_id", "reason"):
        if not isinstance(payload.get(field), str) or not payload[field].strip():
            raise Rejected("missing_field")
    if "value" not in payload:
        raise Rejected("invalid_value")


def check_percent(x):
    if not is_number(x):
        raise Rejected("invalid_value")
    if not 0 <= x <= 100:
        raise Rejected("out_of_range")


def check_value(kind, value):
    """Sprawdza wartość. Dla light i audio można podać tylko część pól."""
    if kind in ("light", "audio"):
        allowed = {"light": {"on", "brightness", "color"}, "audio": {"on", "volume", "scene"}}[kind]
        if not isinstance(value, dict) or not value or not set(value) <= allowed:
            raise Rejected("invalid_value")
        if "on" in value and not isinstance(value["on"], bool):
            raise Rejected("invalid_value")
        if "color" in value and not (isinstance(value["color"], str) and COLOR.fullmatch(value["color"])):
            raise Rejected("invalid_value")
        if "scene" in value and value["scene"] not in SCENES:
            raise Rejected("invalid_value")
        for key in ("brightness", "volume"):
            if key in value:
                check_percent(value[key])
    elif kind == "blinds":
        check_percent(value)
    elif kind == "thermostat":
        if not is_number(value):
            raise Rejected("invalid_value")
        if not SETPOINT_RANGE[0] <= value <= SETPOINT_RANGE[1]:
            raise Rejected("out_of_range")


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


def handle(world, faults, actuator_id, raw, tick):
    """Obsługa jednej akcji. Zwraca pola zdarzenia 'action' do logu."""
    payload = None
    try:
        payload = parse(raw)
        kind, room_id = split_id(actuator_id, world)
        check_fields(payload)
        check_value(kind, payload["value"])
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
