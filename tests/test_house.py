import copy

import config
from clock import Clock
from helpers import ROOT
from world.house import World


def make_world(monkeypatch, initial_state=None):
    monkeypatch.chdir(ROOT)
    cfg = config.load(ROOT / "config/sim.json")
    if initial_state is not None:
        cfg = copy.deepcopy(cfg)
        cfg["scenario"]["initial_state"] = initial_state
    return World(cfg, Clock(cfg["scenario"]["start_time"], 1))


def test_initial_state(monkeypatch):
    rooms = make_world(monkeypatch).rooms
    assert all(r["temp_c"] == 20.5 for r in rooms.values())
    assert all(r["lux"] == 0 and r["heater_u"] == 0 for r in rooms.values())
    assert all(not r["lamp"]["on"] for r in rooms.values())
    assert rooms["salon"]["setpoint_c"] == 21.0
    assert rooms["salon"]["blinds_pos"] == 100
    assert rooms["salon"]["window_open"] is False
    # drzwi: zamknięte tylko łazienka i wejściowe
    assert [r for r, st in rooms.items() if not st["door_open"]] == ["lazienka", "korytarz"]


def test_missing_devices_are_none(monkeypatch):
    rooms = make_world(monkeypatch).rooms
    assert rooms["korytarz"]["setpoint_c"] is None       # brak termostatu
    assert rooms["lazienka"]["blinds_pos"] is None       # brak okna i rolet
    assert rooms["lazienka"]["window_open"] is None
    assert rooms["sypialnia"]["audio"] is None           # brak głośnika
    assert rooms["salon"]["audio"] == {"on": False, "volume": 0, "scene": "off"}


def test_scenario_overrides_initial_state(monkeypatch):
    w = make_world(monkeypatch, {"temp_c": 17.0, "rooms": {"salon": {"window_open": True}}})
    assert w.rooms["kuchnia"]["temp_c"] == 17.0
    assert w.rooms["salon"]["window_open"] is True
    assert w.rooms["kuchnia"]["window_open"] is False


def test_energy_counters_only_for_existing_devices(monkeypatch):
    keys = make_world(monkeypatch).energy_kwh
    assert "heater_korytarz" not in keys
    assert "audio_sypialnia" not in keys
    assert {"base", "heater_salon", "light_korytarz", "audio_salon"} <= set(keys)


def test_to_dict_rounds_floats(monkeypatch):
    w = make_world(monkeypatch)
    w.rooms["salon"]["temp_c"] = 20.123456
    assert w.to_dict()["rooms"]["salon"]["temp_c"] == 20.123


def test_actuators_only_for_existing_devices(monkeypatch):
    ids = make_world(monkeypatch).actuator_ids()
    assert len(ids) == 6 + 4 + 5 + 3     # lampy, rolety, termostaty, głośniki
    assert "thermostat_korytarz" not in ids and "blinds_lazienka" not in ids and "audio_sypialnia" not in ids
