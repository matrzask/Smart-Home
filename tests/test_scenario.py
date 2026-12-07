"""Testy scenariuszy, sterowania czasem i komend (sekcje 3.3, 7.3, 9)."""
import json
import random
from pathlib import Path

import pytest

import config
import sim
from clock import Clock
from helpers import ROOT, run_offline
from scenario import Scenario, event_tick

SCENARIOS = sorted(p.stem for p in (ROOT / "scenarios").glob("*.json"))


@pytest.fixture(autouse=True)
def in_project_root(monkeypatch):
    monkeypatch.chdir(ROOT)


def test_five_scenarios_exist():
    assert SCENARIOS == ["awaria_czujnika", "mrozny_sloneczny_dzien", "niespodziewany_powrot",
                         "poranek_wyjscie", "wieczor_filmowy"]


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario_runs(tmp_path, name):
    events = run_offline(tmp_path, name, "--scenario", f"scenarios/{name}.json")
    scen = json.loads((ROOT / f"scenarios/{name}.json").read_text(encoding="utf-8"))
    assert events[-1]["type"] == "run_end"
    assert sum(e["type"] == "state" for e in events) == scen["ticks"]
    for e in scen["events"]:          # każde zdarzenie scenariusza widać w logu
        tick = event_tick(e["time"], scen["start_time"], 1)
        assert any(ev.get("tick") == tick and ev["type"] in ("user_command", "fault", "scenario_event")
                   for ev in events)


def test_event_tick_crosses_midnight():
    assert event_tick("20:00", "2027-01-11T17:00:00", 1) == 180
    assert event_tick("01:00", "2027-01-11T23:00:00", 1) == 120


def test_word_drop_noise():
    scen = {"events": [], "start_time": "2027-01-11T17:00:00"}
    assert Scenario(scen, 1, random.Random(0), 0.0).noisy_text("Przygotuj dom na film") == "Przygotuj dom na film"
    assert Scenario(scen, 1, random.Random(0), 1.0).noisy_text("Przygotuj dom na film") == ""
    texts = {Scenario(scen, 1, random.Random(s), 0.5).noisy_text("a b c d e f") for s in range(20)}
    assert len(texts) > 5


def test_movie_scenario_log(tmp_path):
    events = run_offline(tmp_path, "film")
    (cmd,) = [e for e in events if e["type"] == "user_command"]
    assert cmd["tick"] == 180 and cmd["source"] == "script" and cmd["speaker"] == "rodzic_1"
    assert cmd["expected"]["audio_salon"] == {"on": True, "scene": "movie"}
    assert cmd["accepted"] is True and cmd["reason"] == "ok"
    state = [e for e in events if e["type"] == "state" and e["tick"] == 200][0]["state"]
    assert state["residents"]["rodzic_1"]["activity"] == "movie"
    assert state["residents"]["rodzic_1"]["location"] == "salon"


def test_scenario_noise_override(monkeypatch):
    cfg = config.load(ROOT / "config/sim.json", scenario="scenarios/awaria_czujnika.json")
    assert cfg["sim"]["noise"]["delay_ticks"] == 2


def test_sensor_delay_in_failure_scenario(tmp_path):
    events = run_offline(tmp_path, "aw", "--scenario", "scenarios/awaria_czujnika.json")
    sensors = [e for e in events if e["type"] == "sensor"]
    assert sensors[0]["tick"] == 2 and all(e["tick"] - e["delayed_from_tick"] == 2 for e in sensors)


# --- walidacja zdarzeń ---

def write_scenario(tmp_path, events):
    scen = json.loads((ROOT / "scenarios/wieczor_filmowy.json").read_text(encoding="utf-8"))
    scen["events"] = events
    path = tmp_path / "scen.json"
    path.write_text(json.dumps(scen), encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("event, message", [
    ({"time": "20:00", "type": "party"}, "nieznany typ"),
    ({"time": "20:00", "type": "command", "room": "salon"}, "text"),
    ({"time": "12:00", "type": "command", "room": "salon", "text": "x"}, "poza czasem"),
    ({"time": "20:00", "type": "open_window", "room": "lazienka"}, "nie ma okna"),
    ({"time": "20:00", "type": "override_schedule", "resident": "babcia", "activity": "home",
      "room": "salon", "duration_ticks": 5}, "babcia"),
    ({"time": "20:00", "type": "set_activity", "residents": ["dziecko"], "activity": "home",
      "duration_ticks": 5}, "pokój"),
    ({"time": "20:00", "type": "weather", "params": {"snieg": 1}}, "snieg"),
    ({"time": "20:00", "type": "fault", "fault": "pozar", "target": "temp_salon", "duration_ticks": 5}, "pozar"),
])
def test_invalid_events_are_reported(tmp_path, event, message):
    with pytest.raises(config.ConfigError, match=message):
        config.load(ROOT / "config/sim.json", scenario=write_scenario(tmp_path, [event]))


def test_fault_for_missing_device_is_reported(tmp_path):
    path = write_scenario(tmp_path, [{"time": "20:00", "type": "fault", "fault": "sensor_freeze",
                                      "target": "setpoint_korytarz", "duration_ticks": 5}])
    with pytest.raises(SystemExit):
        sim.main(["--offline", "--scenario", path, "--runs-dir", str(tmp_path)])


def test_window_and_weather_events(tmp_path):
    path = write_scenario(tmp_path, [
        {"time": "18:00", "type": "open_window", "room": "salon"},
        {"time": "18:30", "type": "close_window", "room": "salon"},
        {"time": "19:00", "type": "weather", "params": {"t_mean_c": -20.0}},
    ])
    events = run_offline(tmp_path, "w", "--scenario", path)
    state = {e["tick"]: e["state"] for e in events if e["type"] == "state"}
    assert state[60]["rooms"]["salon"]["window_open"] is True
    assert state[89]["rooms"]["salon"]["window_open"] is True
    assert state[90]["rooms"]["salon"]["window_open"] is False
    assert state[120]["weather"]["t_out_c"] < state[119]["weather"]["t_out_c"] - 15


# --- sterowanie czasem i komendy na żywo ---

def test_control_commands():
    c = Clock("2027-01-11T17:00:00", 1)
    assert sim.handle_control(b'{"cmd": "pause"}', c) == {"cmd": "pause", "factor": None, "accepted": True}
    assert c.paused
    sim.handle_control(b'{"cmd": "resume"}', c)
    assert not c.paused
    assert sim.handle_control(b'{"cmd": "speed", "factor": 4}', c)["accepted"] and c.speed_factor == 4
    assert not sim.handle_control(b'{"cmd": "speed", "factor": 50}', c)["accepted"] and c.speed_factor == 4
    assert not sim.handle_control(b'{"cmd": "jump"}', c)["accepted"]
    assert not sim.handle_control(b'nie json', c)["accepted"]


def test_live_commands():
    from helpers import make_world
    world, _ = make_world()
    live = b'{"tick": 5, "room": "salon", "text": "Zgas swiatlo", "source": "live"}'
    assert sim.live_command(live, world) == {
        "room": "salon", "text": "Zgas swiatlo", "text_original": "Zgas swiatlo", "source": "live",
        "speaker": None, "expected": None, "accepted": True, "reason": "ok"}
    # własne komendy symulatora wracają z brokera: pomijamy, są już w logu
    assert sim.live_command(b'{"room": "salon", "text": "x", "source": "script"}', world) is None


@pytest.mark.parametrize("raw, reason", [
    (b"nie json", "invalid_json"),
    (b"[]", "invalid_json"),
    (b'{"room": "salon", "text": "x", "source": "Live"}', "invalid_source"),
    (b'{"room": "salon", "text": "x"}', "invalid_source"),
    (b'{"room": "salon", "source": "live"}', "missing_text"),
    (b'{"room": "salon", "text": "   ", "source": "live"}', "missing_text"),
    (b'{"room": "garaz", "text": "x", "source": "live"}', "unknown_room"),
    (b'{"text": "x", "source": "live"}', "unknown_room"),
])
def test_invalid_live_commands_are_logged(raw, reason):
    from helpers import make_world
    world, _ = make_world()
    fields = sim.live_command(raw, world)
    assert fields["accepted"] is False and fields["reason"] == reason


def test_inbox_messages_are_handled_in_loop(tmp_path):
    """Akcja, komenda na żywo i sterowanie podane przez Inbox (bez brokera) trafiają do logu w kroku 0."""
    inbox = sim.Inbox()
    inbox.add("or/actuators/light_salon/set", b'{"value": {"on": false}, "agent_id": "a", "tick": 0, "reason": "r"}')
    inbox.add("or/user/command", b'{"tick": 0, "room": "salon", "text": "hej", "source": "live"}')
    inbox.add("or/sim/control", b'{"cmd": "speed", "factor": 2}')
    inbox.add("or/inny/temat", b'{}')
    args = sim.parse_args(["--offline", "--runs-dir", str(tmp_path), "--run-id", "x"])
    sim.run(args, inbox)
    events = [json.loads(l) for l in (tmp_path / "x/events.jsonl").read_text(encoding="utf-8").splitlines()]
    first = [e for e in events if e.get("tick") == 0 and e["type"] in ("action", "user_command", "sim_control")]
    assert [e["type"] for e in first] == ["sim_control", "action", "user_command"]
    assert first[1]["accepted"] and first[1]["latency_ticks"] == 0
