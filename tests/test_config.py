import json

import pytest

import config
from helpers import ROOT


def load_default(**kw):
    return config.load(ROOT / "config/sim.json", **kw)


def test_default_config_loads(monkeypatch):
    monkeypatch.chdir(ROOT)  # ścieżki house/scenario w sim.json są względem katalogu projektu
    cfg = load_default()
    assert set(cfg) == {"sim", "house", "scenario"}
    assert list(cfg["house"]["rooms"]) == ["salon", "kuchnia", "sypialnia", "pokoj_dziecka", "lazienka", "korytarz"]
    assert [r["id"] for r in cfg["house"]["residents"]] == ["rodzic_1", "rodzic_2", "dziecko"]


def test_cli_overrides(monkeypatch):
    monkeypatch.chdir(ROOT)
    cfg = load_default(seed=7, tick_real_seconds=0.5)
    assert cfg["sim"]["seed"] == 7
    assert cfg["sim"]["tick_real_seconds"] == 0.5


def write_sim(tmp_path, **changes):
    sim = json.loads((ROOT / "config/sim.json").read_text(encoding="utf-8"))
    sim["house"] = str(ROOT / "config/house.json")
    sim["scenario"] = str(ROOT / "scenarios/wieczor_filmowy.json")
    sim.update(changes)
    path = tmp_path / "sim.json"
    path.write_text(json.dumps(sim), encoding="utf-8")
    return path


def test_missing_key_is_reported(tmp_path):
    path = write_sim(tmp_path)
    sim = json.loads(path.read_text())
    del sim["noise"]["dropout_prob"]
    path.write_text(json.dumps(sim))
    with pytest.raises(config.ConfigError, match="dropout_prob"):
        config.load(path)


def test_unknown_room_in_schedule_is_reported(tmp_path):
    house = json.loads((ROOT / "config/house.json").read_text(encoding="utf-8"))
    house["residents"][0]["schedule"]["weekday"][0]["rooms"] = {"garaz": 1.0}
    house_path = tmp_path / "house.json"
    house_path.write_text(json.dumps(house))
    with pytest.raises(config.ConfigError, match="garaz"):
        config.load(write_sim(tmp_path, house=str(house_path)))


def test_missing_file_is_reported(tmp_path):
    with pytest.raises(config.ConfigError, match="brak pliku"):
        config.load(write_sim(tmp_path, scenario="nie_ma.json"))


def test_schedule_gap_is_reported(tmp_path):
    house = json.loads((ROOT / "config/house.json").read_text(encoding="utf-8"))
    house["residents"][0]["schedule"]["weekday"][1]["from"] = "06:45"
    house_path = tmp_path / "house.json"
    house_path.write_text(json.dumps(house))
    with pytest.raises(config.ConfigError, match="nie zaczyna się"):
        config.load(write_sim(tmp_path, house=str(house_path)))


def test_unknown_random_fault_type_is_reported(tmp_path):
    sim_path = write_sim(tmp_path)
    sim = json.loads(sim_path.read_text())
    sim["random_faults"]["types"] = ["pozar"]
    sim_path.write_text(json.dumps(sim))
    with pytest.raises(config.ConfigError, match="pozar"):
        config.load(sim_path)


def write_scenario_rooms(tmp_path, rooms):
    scen = json.loads((ROOT / "scenarios/wieczor_filmowy.json").read_text(encoding="utf-8"))
    scen["initial_state"] = {"rooms": rooms}
    path = tmp_path / "scen.json"
    path.write_text(json.dumps(scen), encoding="utf-8")
    return write_sim(tmp_path, scenario=str(path))


@pytest.mark.parametrize("rooms, match", [
    ({"lazienka": {"window_open": True}}, "nie ma okna"),
    ({"korytarz": {"setpoint_c": 22}}, "nie ma termostatu"),
    ({"lazienka": {"blinds_pos": 0}}, "nie ma rolet"),
    ({"sypialnia": {"audio": {"on": True}}}, "nie ma głośnika"),
    ({"salon": {"okno": True}}, "nieznane pole 'okno'"),
])
def test_initial_state_rooms_only_existing_devices(tmp_path, rooms, match):
    with pytest.raises(config.ConfigError, match=match):
        config.load(write_scenario_rooms(tmp_path, rooms))


def test_initial_state_rooms_valid(tmp_path):
    cfg = config.load(write_scenario_rooms(tmp_path, {"salon": {"window_open": True, "temp_c": 18.0}}))
    assert cfg["scenario"]["initial_state"]["rooms"]["salon"]["window_open"] is True
