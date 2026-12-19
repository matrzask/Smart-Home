"""Testy scenariuszy, sterowania czasem i komend (sekcje 3.3, 7.3, 9)."""
import json
import random
from pathlib import Path

import pytest

import config
import sim
from clock import Clock
from faults import Faults
from helpers import ROOT, run_offline
from scenario import Scenario, event_tick

SCENARIOS = sorted(p.stem for p in (ROOT / "scenarios").glob("*.json"))


@pytest.fixture(autouse=True)
def in_project_root(monkeypatch):
    monkeypatch.chdir(ROOT)


def test_phase2_scenarios_exist():
    assert {"awaria_czujnika", "mrozny_sloneczny_dzien", "niespodziewany_powrot",
            "poranek_wyjscie", "wieczor_filmowy"} <= set(SCENARIOS)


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
    assert Scenario(scen, 1, random.Random(0), {"command_word_drop_prob": 0.0}).noisy_text("Przygotuj dom na film") == "Przygotuj dom na film"
    assert Scenario(scen, 1, random.Random(0), {"command_word_drop_prob": 1.0}).noisy_text("Przygotuj dom na film") == ""
    texts = {Scenario(scen, 1, random.Random(s), {"command_word_drop_prob": 0.5}).noisy_text("a b c d e f") for s in range(20)}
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

@pytest.fixture
def control_env():
    from helpers import make_world
    world, cfg = make_world()
    sensor_ids = [sid for sid, _, _ in sim.sensor_list(world)]
    faults = Faults(world, cfg["sim"]["random_faults"], random.Random(0), sensor_ids, world.actuator_ids())
    return Clock("2027-01-11T17:00:00", 1), faults, world


def control(env, raw, tick=0):
    clock, faults, _ = env
    return sim.handle_control(raw, clock, faults, {}, tick)


def test_control_commands(control_env):
    c = control_env[0]
    fields, fault_event = control(control_env, b'{"cmd": "pause"}')
    assert fields == {"cmd": "pause", "factor": None, "accepted": True, "reason": "ok"} and fault_event is None
    assert c.paused
    control(control_env, b'{"cmd": "resume"}')
    assert not c.paused
    assert control(control_env, b'{"cmd": "speed", "factor": 4}')[0]["accepted"] and c.speed_factor == 4


@pytest.mark.parametrize("raw, reason", [
    (b"nie json", "invalid_json"),
    (b"[]", "invalid_json"),
    (b'{"cmd": "jump"}', "unknown_cmd:jump"),
    (b'{"factor": 2}', "unknown_cmd:null"),
    (b'{"cmd": "speed", "factor": 50}', "out_of_range:factor"),
    (b'{"cmd": "speed", "factor": "4"}', "invalid_value:factor"),
    (b'{"cmd": "speed"}', "invalid_value:factor"),
    (b'{"cmd": "fault", "fault": "explode", "target": "temp_salon", "duration_ticks": 5}', "unknown_fault:explode"),
    (b'{"cmd": "fault", "fault": "sensor_freeze", "target": "temp_garaz", "duration_ticks": 5}', "unknown_target:temp_garaz"),
    (b'{"cmd": "fault", "fault": "sensor_freeze", "target": "light_salon", "duration_ticks": 5}',
     "unknown_target:light_salon"),
    (b'{"cmd": "fault", "fault": "actuator_stuck", "target": "temp_salon", "duration_ticks": 5}',
     "unknown_target:temp_salon"),
    (b'{"cmd": "fault", "fault": "sensor_freeze", "target": "temp_salon", "duration_ticks": 0}', "invalid_value:duration_ticks"),
    (b'{"cmd": "fault", "fault": "sensor_freeze", "target": "temp_salon", "duration_ticks": 2.5}', "invalid_value:duration_ticks"),
    (b'{"cmd": "fault", "fault": "sensor_freeze", "target": "temp_salon"}', "invalid_value:duration_ticks"),
])
def test_invalid_control_is_rejected(control_env, raw, reason):
    c, faults, _ = control_env
    fields, fault_event = control(control_env, raw)
    assert (fields["accepted"], fields["reason"]) == (False, reason)
    assert fault_event is None and faults.active == {} and c.speed_factor == 1.0


def test_live_fault(control_env):
    _, faults, world = control_env
    raw = b'{"cmd": "fault", "fault": "sensor_offline", "target": "motion_salon", "duration_ticks": 30}'
    fields, fault_event = control(control_env, raw, tick=12)
    assert fields == {"cmd": "fault", "factor": None, "fault": "sensor_offline", "target": "motion_salon",
                      "duration_ticks": 30, "accepted": True, "reason": "ok"}
    assert fault_event == {"fault": "sensor_offline", "target": "motion_salon", "phase": "start", "source": "live"}
    assert world.faults_active == [{"fault": "sensor_offline", "target": "motion_salon",
                                    "until_tick": 42, "source": "live"}]
    # drugi raz na to samo urządzenie: odrzucone, pierwsza awaria trwa dalej
    fields, fault_event = control(control_env, raw.replace(b"sensor_offline", b"sensor_freeze"), tick=13)
    assert (fields["reason"], fault_event) == ("target_busy:motion_salon", None)
    assert faults.sensor_fault("motion_salon") == "sensor_offline"


def test_live_fault_in_run(tmp_path):
    """Awaria na żywo w pełnym przebiegu: zdarzenie fault ze startem i końcem, czujnik milknie."""
    inbox = sim.Inbox()
    inbox.add("or/sim/control",
              b'{"cmd": "fault", "fault": "sensor_offline", "target": "temp_salon", "duration_ticks": 3}')
    sim.run(sim.parse_args(["--offline", "--runs-dir", str(tmp_path), "--run-id", "f"]), inbox)
    events = [json.loads(l) for l in (tmp_path / "f/events.jsonl").read_text(encoding="utf-8").splitlines()]
    faults = [(e["tick"], e["phase"], e["target"]) for e in events
              if e["type"] == "fault" and e["source"] == "live"]
    assert faults == [(0, "start", "temp_salon"), (3, "end", "temp_salon")]
    measured = {e["tick"]: e["measured"] for e in events if e["type"] == "sensor" and e["sensor"] == "temp_salon"}
    assert all(measured[t] is None for t in range(3))
    assert any(measured[t] is not None for t in range(3, 10))  # po awarii znowu publikuje (poza gubieniem próbek)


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
    (b'{"room": ["salon"], "text": "x", "source": "live"}', "unknown_room"),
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


def test_scenario_fault_ends_live_fault_on_same_target(tmp_path):
    """Wieczór filmowy zamraża temp_salon o 18:30 (krok 90). Awaria na żywo na tym czujniku dostaje wtedy end."""
    inbox = sim.Inbox()
    inbox.add("or/sim/control",
              b'{"cmd": "fault", "fault": "sensor_offline", "target": "temp_salon", "duration_ticks": 200}')
    sim.run(sim.parse_args(["--offline", "--runs-dir", str(tmp_path), "--run-id", "f"]), inbox)
    events = [json.loads(l) for l in (tmp_path / "f/events.jsonl").read_text(encoding="utf-8").splitlines()]
    faults = [(e["tick"], e["fault"], e["phase"], e["source"]) for e in events
              if e["type"] == "fault" and e["target"] == "temp_salon"]
    assert faults == [(0, "sensor_offline", "start", "live"), (90, "sensor_offline", "end", "live"),
                      (90, "sensor_freeze", "start", "scenario"), (150, "sensor_freeze", "end", "scenario")]


def test_no_broker_gives_message_and_no_run_dir(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        sim.main(["--port", "1", "--runs-dir", str(tmp_path), "--run-id", "x"])
    assert "docker compose up -d" in str(e.value.code)
    assert not (tmp_path / "x").exists()
