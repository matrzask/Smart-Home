"""Agent regułowy: reguły bez MQTT i pełny przebieg symulatora z agentami we wszystkich pokojach."""
import json
import sys

import pytest

from helpers import ROOT

sys.path.insert(0, str(ROOT / "agents"))
import rule_agent  # noqa: E402
from rule_agent import RuleAgent  # noqa: E402

PARAMS = {"comfort_c": 22.0, "cold_below_c": 21.0, "eco_c": 18.0,
          "vacant_after_ticks": 30, "sensor_stale_ticks": 5}
PERIOD = 5


def reading(tick, value):
    return {"tick": tick, "sim_time": "2027-01-11T17:00:00", "value": value, "unit": ""}


def feed(agent, tick, temp=None, motion=None, setpoint=None):
    """Zegar kroku tick (z ewentualną decyzją), potem czujniki z tego kroku, jak w symulatorze."""
    action = agent.on_clock(tick)
    for kind, value in (("temp", temp), ("motion", motion), ("setpoint", setpoint)):
        if value is not None:
            agent.on_sensor(f"{kind}_{agent.room}", reading(tick, value))
    return action


def make_agent(room="salon"):
    return RuleAgent(room, PARAMS, PERIOD)


def test_config_file_matches_agent():
    cfg = rule_agent.load_config()
    assert cfg["decision_period_ticks"] >= 1
    assert set(cfg["rule_agent"]) == set(PARAMS)
    assert cfg["rule_agent"]["eco_c"] < cfg["rule_agent"]["comfort_c"]
    for value in (cfg["rule_agent"]["eco_c"], cfg["rule_agent"]["comfort_c"]):
        assert 16 <= value <= 26  # zakres termostatu z contracts/api.md


def test_only_rooms_with_thermostat():
    assert "korytarz" not in rule_agent.ROOMS
    with pytest.raises(ValueError):
        RuleAgent("korytarz", PARAMS, PERIOD)


def test_no_action_without_known_setpoint():
    agent = make_agent()
    for t in range(0, 50):
        assert feed(agent, t, temp=19.0, motion=1) is None


def test_r1_motion_and_cold_raises_setpoint_on_cadence_only():
    agent = make_agent()
    feed(agent, 0, temp=19.0, motion=1, setpoint=18.0)
    for t in range(1, 5):  # poza kadencją nic nie wysyła
        assert feed(agent, t, temp=19.0, motion=0, setpoint=18.0) is None
    action = feed(agent, 5)
    assert action["value"] == 22.0
    assert action["agent_id"] == "rule_agent_salon"
    assert action["tick"] == 5
    assert action["reason"].startswith("R1")


def test_r1_does_not_lower_higher_setpoint_and_needs_cold():
    agent = make_agent()
    feed(agent, 0, temp=19.0, motion=1, setpoint=23.0)  # mieszkaniec ustawił 23 °C
    assert feed(agent, 5) is None
    agent = make_agent()
    feed(agent, 0, temp=21.5, motion=1, setpoint=18.0)  # ciepło: nie grzejemy mocniej
    assert feed(agent, 5) is None


def test_r1_needs_fresh_temperature():
    agent = make_agent()
    feed(agent, 0, temp=19.0, setpoint=18.0)
    for t in range(1, 10):
        feed(agent, t, motion=1, setpoint=18.0)  # temperatura nie przychodzi (np. sensor_offline)
    assert feed(agent, 10) is None


def test_r2_vacancy_lowers_setpoint():
    agent = make_agent()
    feed(agent, 0, temp=21.0, motion=1, setpoint=21.0)
    actions = [feed(agent, t, temp=21.0, motion=0, setpoint=21.0) for t in range(1, 40)]
    sent = [a for a in actions if a]
    assert len(sent) == 1
    assert sent[0]["value"] == 18.0 and sent[0]["tick"] == 35  # pierwsza decyzja po 30 krokach ciszy
    assert sent[0]["reason"].startswith("R2")


def test_r2_counts_from_start_when_no_motion_seen():
    agent = make_agent()
    actions = [feed(agent, t, temp=21.0, motion=0, setpoint=21.0) for t in range(0, 40)]
    assert [a["tick"] for a in actions if a] == [35]


def test_r2_not_when_motion_sensor_is_silent():
    agent = make_agent()
    feed(agent, 0, temp=21.0, motion=1, setpoint=21.0)
    for t in range(1, 60):  # czujnik ruchu milczy: to nie znaczy, że pokój jest pusty
        assert feed(agent, t, temp=21.0, setpoint=21.0) is None


def test_same_command_waits_for_confirmation_then_retries():
    agent = make_agent()
    feed(agent, 0, temp=19.0, motion=1, setpoint=18.0)
    first = feed(agent, 5, temp=19.0, motion=1, setpoint=18.0)
    assert first["value"] == 22.0
    # nastawa się nie zmienia (np. actuator_stuck): powtórka dopiero po dwóch okresach
    later = [feed(agent, t, temp=19.0, motion=1, setpoint=18.0) for t in range(6, 16)]
    assert [a["tick"] for a in later if a] == [15]


def test_rejected_ack_allows_retry():
    agent = make_agent()
    feed(agent, 0, temp=19.0, motion=1, setpoint=18.0)
    feed(agent, 5, temp=19.0, motion=1, setpoint=18.0)
    agent.on_ack({"agent_id": "rule_agent_salon", "request_tick": 5, "accepted": False, "reason": "out_of_range"})
    assert feed(agent, 10)["value"] == 22.0


def test_ack_of_other_agent_is_ignored():
    agent = make_agent()
    feed(agent, 0, temp=19.0, motion=1, setpoint=18.0)
    feed(agent, 5, temp=19.0, motion=1, setpoint=18.0)
    assert agent.on_ack({"agent_id": "ktos_inny", "request_tick": 5, "accepted": False}) is None
    assert feed(agent, 10) is None


def test_delayed_reading_does_not_overwrite_newer():
    agent = make_agent()
    agent.on_sensor("temp_salon", reading(10, 21.5))
    agent.on_sensor("temp_salon", reading(8, 19.0))  # spóźniona próbka ze starszego kroku
    assert agent.temp == (21.5, 10)


def test_ignores_other_rooms_and_bad_values():
    agent = make_agent("kuchnia")
    agent.on_sensor("temp_salon", reading(1, 15.0))
    agent.on_sensor("temp_kuchnia", reading(1, "zimno"))
    agent.on_sensor("motion_kuchnia", {"value": 1})  # brak tick
    agent.on_sensor("lux_kuchnia", reading(1, 100))
    assert agent.temp is None and agent.last_motion is None


def test_reset_forgets_previous_run():
    agent = make_agent()
    feed(agent, 0, temp=19.0, motion=1, setpoint=18.0)
    agent.reset()
    assert agent.setpoint is None and agent.start_tick is None and agent.sent is None


# ---------------------------------------------------------------------------- pełny przebieg

@pytest.fixture
def run_with_agents(tmp_path, monkeypatch):
    """Symulator z agentami we wszystkich pokojach z termostatem, bez brokera i bez czekania.

    Publikacje symulatora od razu trafiają do agentów, a ich rozkazy do skrzynki symulatora,
    tak jak przez broker, gdy agent odpowie w tym samym kroku.
    """
    import sim
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(sim.time, "sleep", lambda s: None)
    agents = [RuleAgent(room, PARAMS, PERIOD) for room in rule_agent.ROOMS]

    class Broker:
        def __init__(self, broker, port, run_id, inbox):
            self.inbox = inbox

        def publish(self, topic, payload, qos=0):
            data = json.loads(json.dumps(payload))
            for agent in agents:
                if topic == "or/clock":
                    action = agent.on_clock(data["tick"])
                    if action:
                        self.inbox.add(f"or/actuators/{agent.actuator_id}/set", json.dumps(action).encode())
                elif topic.startswith("or/sensors/"):
                    agent.on_sensor(topic.rsplit("/", 1)[-1], data)
                elif topic == f"or/actuators/{agent.actuator_id}/ack":
                    agent.on_ack(data)
                elif topic == "or/control" and data["event"] == "start":
                    agent.reset()

        def close(self):
            pass

    monkeypatch.setattr(sim, "Mqtt", Broker)

    def run(seed):
        sim.run(sim.parse_args(["--seed", str(seed), "--run-id", "agenci", "--runs-dir", str(tmp_path)]))
        lines = (tmp_path / "agenci" / "events.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]
    return run


def test_end_to_end_actions_accepted_and_applied(run_with_agents):
    events = run_with_agents(1)
    actions = [e for e in events if e["type"] == "action"]
    assert actions, "agenci nie wysłali żadnej akcji"
    assert all(a["accepted"] and a["reason"] == "ok" for a in actions)
    assert all(a["latency_ticks"] == 1 for a in actions)  # decyzja w kroku t, wykonanie w t+1
    assert {a["agent_id"] for a in actions} <= {f"rule_agent_{r}" for r in rule_agent.ROOMS}
    assert {a["payload"]["value"] for a in actions} <= {PARAMS["comfort_c"], PARAMS["eco_c"]}
    assert all((a["tick"] - 1) % PERIOD == 0 for a in actions)  # tylko w krokach kadencji

    states = {e["tick"]: e["state"] for e in events if e["type"] == "state"}
    for a in actions:  # przyjęta akcja zmienia nastawę w prawdziwym stanie
        room = a["actuator"].split("_", 1)[1]
        assert states[a["tick"]]["rooms"][room]["setpoint_c"] == a["payload"]["value"]


def test_end_to_end_saves_energy_against_no_agents(run_with_agents, tmp_path):
    from helpers import run_offline
    with_agents = run_with_agents(1)[-1]
    without = run_offline(tmp_path, "bez", "--seed", "1")[-1]
    assert with_agents["energy_total_kwh"] < without["energy_total_kwh"]
