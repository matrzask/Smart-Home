"""Pełny przebieg w trybie offline: struktura logu i determinizm."""
import json

import pytest

from helpers import ROOT, run_offline


@pytest.fixture(autouse=True)
def in_project_root(monkeypatch):
    monkeypatch.chdir(ROOT)


def test_log_structure(tmp_path):
    events = run_offline(tmp_path, "a")
    assert events[0]["type"] == "run_start"
    assert events[0]["config"]["scenario"]["name"] == "wieczor_filmowy"
    assert events[-1]["type"] == "run_end"
    states = [e for e in events if e["type"] == "state"]
    assert len(states) == 360
    assert [s["tick"] for s in states] == list(range(360))
    assert states[0]["sim_time"] == "2027-01-11T17:00:00"
    assert states[-1]["sim_time"] == "2027-01-11T22:59:00"
    for e in events[1:-1]:
        assert list(e)[:3] == ["type", "tick", "sim_time"]


def test_config_saved(tmp_path):
    run_offline(tmp_path, "a", "--seed", "5")
    saved = json.loads((tmp_path / "a" / "config.json").read_text(encoding="utf-8"))
    assert saved["sim"]["seed"] == 5
    assert set(saved) == {"sim", "house", "scenario"}


def test_same_seed_same_log(tmp_path):
    a = run_offline(tmp_path, "a", "--seed", "3")
    b = run_offline(tmp_path, "b", "--seed", "3")
    strip = lambda evs: [e for e in evs if e["type"] not in ("run_start", "run_end")]
    assert strip(a) == strip(b)


def test_energy_never_decreases(tmp_path):
    states = [e["state"] for e in run_offline(tmp_path, "a") if e["type"] == "state"]
    totals = [s["energy_total_kwh"] for s in states]
    costs = [s["cost_total_pln"] for s in states]
    assert all(a <= b for a, b in zip(totals, totals[1:]))
    assert all(a <= b for a, b in zip(costs, costs[1:]))
    assert totals[-1] > 0


def test_different_seed_different_weather(tmp_path):
    def t_out(run_id, seed):
        return [e["state"]["weather"]["t_out_c"] for e in run_offline(tmp_path, run_id, "--seed", seed)
                if e["type"] == "state"]
    assert t_out("a", "1") == t_out("b", "1")
    assert t_out("a", "1") != t_out("c", "2")


def test_actions_get_ack_over_mqtt(tmp_path, monkeypatch):
    """Z brokerem: każda akcja dostaje odpowiedź na or/actuators/<actuator_id>/ack (atrapa klienta MQTT)."""
    import sim

    published = []

    class FakeMqtt:
        def __init__(self, broker, port, run_id, inbox):
            pass

        def publish(self, topic, payload, qos=0):
            published.append((topic, payload))

        def close(self):
            pass

    monkeypatch.setattr(sim, "Mqtt", FakeMqtt)
    monkeypatch.setattr(sim.time, "sleep", lambda s: None)
    inbox = sim.Inbox()
    good = {"value": 18, "agent_id": "a1", "tick": 0, "reason": "test"}
    inbox.add("or/actuators/thermostat_salon/set", json.dumps(good).encode())
    inbox.add("or/actuators/blinds_lazienka/set", json.dumps(good).encode())
    sim.run(sim.parse_args(["--seed", "1", "--run-id", "ack", "--runs-dir", str(tmp_path)]), inbox)

    acks = [(t, p) for t, p in published if t.endswith("/ack")]
    assert [t for t, _ in acks] == ["or/actuators/thermostat_salon/ack", "or/actuators/blinds_lazienka/ack"]
    assert [(p["accepted"], p["reason"], p["agent_id"], p["tick"]) for _, p in acks] == [
        (True, "ok", "a1", 0), (False, "no_such_device:blinds_lazienka", "a1", 0)]
