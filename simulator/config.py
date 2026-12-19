"""Wczytanie konfiguracji: config/sim.json + config/house.json + scenariusz.

Wynik to jeden słownik z trzema częściami:
  {"sim": {...}, "house": {...}, "scenario": {...}}
Ten słownik trafia w całości do runs/<run_id>/config.json i do zdarzenia run_start.
"""
import json
import sys
from pathlib import Path

from clock import hhmm_to_minutes
from scenario import event_tick

# Klucze, bez których symulator nie ruszy. Brak któregoś = czytelny błąd zamiast KeyError w połowie przebiegu.
SIM_KEYS = ["seed", "scenario", "house", "minutes_per_tick", "tick_real_seconds",
            "publish_viewer_state", "weather_update_ticks", "contact_heartbeat_ticks",
            "max_action_age_ticks", "noise", "random_faults", "tariff", "physics"]
NOISE_KEYS = ["temp_sd_c", "lux_rel_sd", "dropout_prob", "delay_ticks", "pir_detect_prob",
              "pir_false_prob", "contact_flip_prob", "command_word_drop_prob"]
# pozostałe parametry szumu to prawdopodobieństwa (0-1)
NOISE_NOT_PROB = ["temp_sd_c", "lux_rel_sd", "delay_ticks"]
RANDOM_FAULT_KEYS = ["prob_per_tick", "duration_ticks", "types"]
FAULT_TYPES = ["sensor_freeze", "sensor_offline", "actuator_stuck"]
TARIFF_KEYS = ["cheap_hours", "price_cheap_pln_kwh", "price_peak_pln_kwh"]
PHYSICS_KEYS = ["heat_capacity_j_per_k_per_m2", "ua_w_per_k_per_m2", "window_open_ua_w_per_k",
                "door_open_ua_w_per_k", "person_heat_w", "solar_gain_factor", "heater_band_c",
                "heater_inertia", "daylight_lux_per_w_m2", "daylight_transmission",
                "blinds_speed_pct_per_tick", "base_load_w"]
HOUSE_KEYS = ["hall", "audio_w", "rooms", "initial_state", "behavior", "activity_params", "residents"]
BEHAVIOR_KEYS = ["day_shift_sd_min", "door_stay_open_prob", "pref_periods", "thermostat_diff_c",
                 "thermostat_patience_ticks", "thermostat_prob", "window_too_warm_c", "window_prob",
                 "window_open_ticks", "light_on_below_lux", "light_on_prob", "light_on_brightness",
                 "light_off_prob"]
ROOM_KEYS = ["area_m2", "window_m2", "blinds", "speaker", "thermostat", "heater_kw",
             "lamp_max_lux", "lamp_max_w"]
RESIDENT_KEYS = ["id", "pref_temp_c", "schedule"]
# Pola stanu pokoju, które scenariusz może nadpisać w initial_state.rooms,
# i urządzenie (klucz w house.json/rooms), którego pole wymaga.
ROOM_STATE_KEYS = ["temp_c", "lamp", "blinds_pos", "blinds_target", "setpoint_c", "window_open", "door_open", "audio"]
ROOM_STATE_DEVICE = {"blinds_pos": ("blinds", "rolet"), "blinds_target": ("blinds", "rolet"),
                     "setpoint_c": ("thermostat", "termostatu"), "window_open": ("window_m2", "okna"),
                     "audio": ("speaker", "głośnika")}
SCENARIO_KEYS = ["name", "start_time", "ticks", "weather", "events", "initial_state"]
WEATHER_KEYS = ["t_mean_c", "t_amp_c", "ar_sd_c", "cloud", "rain", "sunrise", "sunset",
                "irradiance_max_w_m2"]


# Wymagane pola zdarzeń scenariusza (oprócz "time" i "type").
EVENT_KEYS = {
    "command": ["room", "text"],
    "fault": ["fault", "target", "duration_ticks"],
    "set_activity": ["residents", "activity", "duration_ticks"],
    "override_schedule": ["resident", "activity", "duration_ticks"],
    "open_window": ["room"],
    "close_window": ["room"],
    "weather": ["params"],
}


class ConfigError(Exception):
    pass


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"brak pliku: {path}")
    except json.JSONDecodeError as e:
        raise ConfigError(f"{path}: niepoprawny JSON ({e})")


def require(d, keys, where):
    missing = [k for k in keys if k not in d]
    if missing:
        raise ConfigError(f"{where}: brak kluczy {missing}")


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def noise_error(params):
    """Sprawdza parametry szumu (z pliku albo z or/sim/control). Zwraca powód '<kod>:<parametr>' albo None."""
    for key, x in params.items():
        if key not in NOISE_KEYS or not is_number(x) or (key == "delay_ticks" and not is_int(x)):
            return f"invalid_value:{key}"
        # górna granica odrzuca też NaN i nieskończoność, które json.loads przepuszcza
        if not 0 <= x <= (sys.float_info.max if key in NOISE_NOT_PROB else 1):
            return f"out_of_range:{key}"
    return None


def validate_noise(params, where):
    for key in params:
        if key not in NOISE_KEYS:
            raise ConfigError(f"{where}: nieznany parametr '{key}'")
    error = noise_error(params)
    if error:
        raise ConfigError(f"{where}: zła wartość ({error})")


def validate_random_faults(params, where):
    """Wspólne dla sim.json i scenariusza, który może podać tylko część kluczy."""
    for key in params:
        if key not in RANDOM_FAULT_KEYS:
            raise ConfigError(f"{where}: nieznany parametr '{key}'")
    for fault in params.get("types", []):
        if fault not in FAULT_TYPES:
            raise ConfigError(f"{where}: nieznany typ awarii '{fault}'")
    prob = params.get("prob_per_tick", 0)
    if not is_number(prob) or not 0 <= prob <= 1:
        raise ConfigError(f"{where}: prob_per_tick musi być liczbą 0-1")
    span = params.get("duration_ticks", [1, 1])
    if not (isinstance(span, list) and len(span) == 2 and all(map(is_int, span)) and 1 <= span[0] <= span[1]):
        raise ConfigError(f"{where}: duration_ticks musi być parą liczb całkowitych [od, do], od >= 1")


def validate_schedule(blocks, rooms, activity_params, where):
    """Plan dnia: bloki bez dziur od 00:00 do 24:00, znane pokoje, prawdopodobieństwa sumują się do 1,
    'away' (poza domem) ma pusty rozkład pokoi, a każdy inny blok niepusty."""
    expected_from = 0
    for block in blocks:
        if hhmm_to_minutes(block["from"]) != expected_from:
            raise ConfigError(f"{where}: blok od {block['from']} nie zaczyna się tam, gdzie kończy poprzedni")
        expected_from = hhmm_to_minutes(block["to"])
        if block["activity"] not in activity_params:
            raise ConfigError(f"{where}: aktywność '{block['activity']}' bez activity_params")
        for room_id in block["rooms"]:
            if room_id not in rooms:
                raise ConfigError(f"{where}: nieznany pokój '{room_id}'")
        if (block["activity"] == "away") != (not block["rooms"]):
            raise ConfigError(f"{where}: blok {block['from']}: tylko 'away' ma pusty rozkład pokoi")
        if block["rooms"] and abs(sum(block["rooms"].values()) - 1) > 1e-6:
            raise ConfigError(f"{where}: blok {block['from']}: prawdopodobieństwa pokoi nie sumują się do 1")
    if expected_from != 24 * 60:
        raise ConfigError(f"{where}: plan nie kończy się o 24:00")


def validate(cfg):
    sim, house, scen = cfg["sim"], cfg["house"], cfg["scenario"]
    require(sim, SIM_KEYS, "sim.json")
    require(sim["noise"], NOISE_KEYS, "sim.json/noise")
    validate_noise(sim["noise"], "sim.json/noise")
    require(sim["random_faults"], RANDOM_FAULT_KEYS, "sim.json/random_faults")
    validate_random_faults(sim["random_faults"], "sim.json/random_faults")
    if not is_int(sim["max_action_age_ticks"]) or sim["max_action_age_ticks"] < 0:
        raise ConfigError("sim.json: max_action_age_ticks musi być liczbą całkowitą >= 0")
    require(sim["tariff"], TARIFF_KEYS, "sim.json/tariff")
    require(sim["physics"], PHYSICS_KEYS, "sim.json/physics")

    require(house, HOUSE_KEYS, "house.json")
    require(house["behavior"], BEHAVIOR_KEYS, "house.json/behavior")
    rooms = house["rooms"]
    for room_id, room in rooms.items():
        require(room, ROOM_KEYS, f"house.json/rooms/{room_id}")
    if house["hall"] not in rooms:
        raise ConfigError(f"house.json: korytarz '{house['hall']}' nie jest na liście pokoi")

    # Każdy pokój użyty w planie dnia musi istnieć, każda aktywność musi mieć parametry.
    for res in house["residents"]:
        require(res, RESIDENT_KEYS, "house.json/residents")
        where = f"house.json/residents/{res['id']}"
        for day_type in ("weekday", "weekend"):
            if day_type not in res["schedule"]:
                raise ConfigError(f"{where}: brak planu '{day_type}'")
            validate_schedule(res["schedule"][day_type], rooms, house["activity_params"],
                              f"{where}/{day_type}")

    require(scen, SCENARIO_KEYS, "scenariusz")
    require(scen["weather"], WEATHER_KEYS, "scenariusz/weather")
    for room_id, values in scen["initial_state"].get("rooms", {}).items():
        if room_id not in rooms:
            raise ConfigError(f"scenariusz/initial_state: nieznany pokój '{room_id}'")
        for key in values:
            if key not in ROOM_STATE_KEYS:
                raise ConfigError(f"scenariusz/initial_state/{room_id}: nieznane pole '{key}'")
            if key in ROOM_STATE_DEVICE:
                device, name = ROOM_STATE_DEVICE[key]
                if not rooms[room_id][device]:
                    raise ConfigError(f"scenariusz/initial_state/{room_id}: pole '{key}', a pokój nie ma {name}")
    validate_noise(scen.get("noise", {}), "scenariusz/noise")
    validate_random_faults(scen.get("random_faults", {}), "scenariusz/random_faults")
    for sid in scen.get("sensor_delay", {}):
        if not isinstance(scen["sensor_delay"][sid], int) or scen["sensor_delay"][sid] < 0:
            raise ConfigError(f"scenariusz/sensor_delay: opóźnienie '{sid}' musi być liczbą całkowitą >= 0")
    resident_ids = [r["id"] for r in house["residents"]]
    for event in scen["events"]:
        validate_event(event, scen, sim, house, resident_ids)


def validate_event(event, scen, sim, house, resident_ids):
    """Sprawdza pola zdarzenia. Cele awarii (czy czujnik/aktuator istnieje) sprawdza sim.py, gdy zna listy urządzeń."""
    where = f"scenariusz/events/{event.get('time')} {event.get('type')}"
    require(event, ["time", "type"], where)
    if event["type"] not in EVENT_KEYS:
        raise ConfigError(f"{where}: nieznany typ zdarzenia")
    require(event, EVENT_KEYS[event["type"]], where)
    if event_tick(event["time"], scen["start_time"], sim["minutes_per_tick"]) >= scen["ticks"]:
        raise ConfigError(f"{where}: zdarzenie poza czasem trwania scenariusza")

    rooms = house["rooms"]
    if "room" in event and event["room"] is not None and event["room"] not in rooms:
        raise ConfigError(f"{where}: nieznany pokój '{event['room']}'")
    if event["type"] in ("open_window", "close_window") and rooms[event["room"]]["window_m2"] <= 0:
        raise ConfigError(f"{where}: pokój '{event['room']}' nie ma okna")
    if event["type"] == "fault" and event["fault"] not in FAULT_TYPES:
        raise ConfigError(f"{where}: nieznany typ awarii '{event['fault']}'")
    if event["type"] == "weather":
        for key in event["params"]:
            if key not in WEATHER_KEYS:
                raise ConfigError(f"{where}: nieznany parametr pogody '{key}'")
    if event["type"] in ("set_activity", "override_schedule"):
        who = event["residents"] if event["type"] == "set_activity" else [event["resident"]]
        for rid in who:
            if rid not in resident_ids:
                raise ConfigError(f"{where}: nieznany mieszkaniec '{rid}'")
        if event["activity"] not in house["activity_params"]:
            raise ConfigError(f"{where}: aktywność '{event['activity']}' bez activity_params")
        if (event["activity"] == "away") != (event.get("room") is None):
            raise ConfigError(f"{where}: pokój podajemy dla każdej aktywności oprócz 'away'")


def load(config_path, seed=None, scenario=None, tick_real_seconds=None):
    """Wczytuje i scala konfigurację. Argumenty różne od None nadpisują wartości z sim.json."""
    sim = read_json(config_path)
    if seed is not None:
        sim["seed"] = seed
    if scenario is not None:
        sim["scenario"] = scenario
    if tick_real_seconds is not None:
        sim["tick_real_seconds"] = tick_real_seconds
    if "house" not in sim or "scenario" not in sim:
        raise ConfigError("sim.json: brak kluczy 'house' lub 'scenario'")

    cfg = {"sim": sim, "house": read_json(sim["house"]), "scenario": read_json(sim["scenario"])}
    validate(cfg)
    # Scenariusz może nadpisać parametry szumu (np. awaria_czujnika: delay_ticks = 2) i losowych awarii.
    # W zapisanym configu przebiegu widać już wartości, które obowiązywały.
    sim["noise"].update(cfg["scenario"].get("noise", {}))
    sim["random_faults"].update(cfg["scenario"].get("random_faults", {}))
    return cfg
