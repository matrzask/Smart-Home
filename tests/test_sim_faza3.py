"""Symulator w fazie 3: szum na żywo, rozmowy agentów w logu, własny transport, powody w pełnym przebiegu."""
import json

import pytest

import sim
from helpers import ROOT, make_world, run_offline
from test_sensors import make_sensors


@pytest.fixture(autouse=True)
def in_project_root(monkeypatch):
    monkeypatch.chdir(ROOT)


def read_log(tmp_path, run_id):
    lines = (tmp_path / run_id / "events.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def args(tmp_path, run_id, *extra):
    return sim.parse_args(["--runs-dir", str(tmp_path), "--run-id", run_id, "--seed", "1", *extra])


def agent_msg(n, sender="coordinator", tick=0):
    return json.dumps({"performative": "inform", "sender": sender, "receiver": "all", "conversation_id": str(n),
                       "content": {"type": "scene"}, "tick": tick, "reason": "test"}).encode()


class Bus:
    """Transport w pamięci: zapisuje publikacje, a funkcja react może odpowiadać do skrzynki symulatora."""

    def __init__(self, inbox, run_id, react=None):
        self.inbox, self.run_id, self.react = inbox, run_id, react
        self.published, self.closed = [], False

    def publish(self, topic, payload, qos=0):
        self.published.append((topic, json.loads(json.dumps(payload)), qos))
        if self.react:
            self.react(self.inbox, topic, payload)

    def close(self):
        self.closed = True


# --- szum na żywo ---

def control_noise(raw, noise):
    from clock import Clock
    return sim.handle_control(raw, Clock("2027-01-11T17:00:00", 1), None, noise, 0)


def test_live_noise_changes_only_given_parameters():
    noise = dict(make_world()[1]["sim"]["noise"])
    before = dict(noise)
    params = {"temp_sd_c": 0.6, "dropout_prob": 0.1, "delay_ticks": 3}
    fields, fault_event = control_noise(json.dumps({"cmd": "noise", "params": params}).encode(), noise)
    assert fields == {"cmd": "noise", "factor": None, "params": params, "accepted": True, "reason": "ok"}
    assert fault_event is None
    assert noise == {**before, **params}


@pytest.mark.parametrize("params, reason", [
    (None, "invalid_value:params"),
    ([1], "invalid_value:params"),
    ({}, "invalid_value:params"),
    ({"temp_sd_c": 0.6, "wiatr": 1}, "invalid_value:wiatr"),
    ({"temp_sd_c": "0.6"}, "invalid_value:temp_sd_c"),
    ({"dropout_prob": True}, "invalid_value:dropout_prob"),
    ({"delay_ticks": 2.5}, "invalid_value:delay_ticks"),
    ({"temp_sd_c": -0.1}, "out_of_range:temp_sd_c"),
    ({"temp_sd_c": float("inf")}, "out_of_range:temp_sd_c"),
    ({"lux_rel_sd": float("nan")}, "out_of_range:lux_rel_sd"),
    ({"temp_sd_c": 0.6, "dropout_prob": 1.1}, "out_of_range:dropout_prob"),
    ({"delay_ticks": -1}, "out_of_range:delay_ticks"),
])
def test_invalid_live_noise_changes_nothing(params, reason):
    noise = dict(make_world()[1]["sim"]["noise"])
    before = dict(noise)
    fields, _ = control_noise(json.dumps({"cmd": "noise", "params": params}).encode(), noise)
    assert (fields["accepted"], fields["reason"]) == (False, reason)
    assert noise == before


@pytest.mark.parametrize("changes", [{5: 3}, {0: 3, 5: 0}, {0: 2, 4: 5, 8: 1, 9: 0}])
def test_delay_change_loses_no_reading(changes):
    """Każdy odczyt wychodzi dokładnie raz, z opóźnieniem, które obowiązywało w kroku pomiaru."""
    _, sensors, _ = make_sensors(noise={"dropout_prob": 0})
    delay, expected, got = 0, {}, {}
    for tick in range(30):
        if tick in changes:
            delay = sensors.noise["delay_ticks"] = changes[tick]
        if tick + delay < 30:
            expected[tick] = tick + delay
        for r in sensors.step(tick, ""):
            if r["sensor"] == "temp_salon":
                assert r["tick"] not in got
                got[r["tick"]] = tick
    assert got == expected
    assert all(when >= 30 for when, _ in sensors.queue)


def test_scenario_sensor_delay_wins_over_live_delay():
    _, sensors, _ = make_sensors(noise={"dropout_prob": 0}, scenario_extra={"sensor_delay": {"temp_salon": 1}})
    sensors.noise["delay_ticks"] = 4
    out = [(t, r["sensor"], r["tick"]) for t in range(6) for r in sensors.step(t, "")]
    assert [m for t, s, m in out if s == "temp_salon"] == [0, 1, 2, 3, 4]
    assert [m for t, s, m in out if s == "temp_kuchnia"] == [0, 1]


def test_live_noise_in_run(tmp_path):
    """Komenda wysłana w kroku 50 działa od 51 i trafia do logu. Opóźnienie działa, choć na starcie było 0."""
    def react(inbox, topic, payload):
        if topic == "or/clock" and payload["tick"] == 50:
            inbox.add("or/sim/control", b'{"cmd": "noise", "params": {"delay_ticks": 3, "dropout_prob": 0}}')

    sim.run(args(tmp_path, "n"), transport=lambda inbox, run_id: Bus(inbox, run_id, react))
    events = read_log(tmp_path, "n")
    (control,) = [e for e in events if e["type"] == "sim_control"]
    assert control["tick"] == 51 and control["params"] == {"delay_ticks": 3, "dropout_prob": 0}
    temp = {e["delayed_from_tick"]: e["tick"] for e in events if e["type"] == "sensor" and e["sensor"] == "temp_salon"}
    assert temp == {**{t: t for t in range(51)}, **{t: t + 3 for t in range(51, 357)}}
    # config przebiegu to warunki startowe, zmiana jest tylko w sim_control
    assert events[0]["config"]["sim"]["noise"]["delay_ticks"] == 0


def test_live_word_drop_reaches_voice_commands(tmp_path):
    inbox = sim.Inbox()
    inbox.add("or/sim/control", b'{"cmd": "noise", "params": {"command_word_drop_prob": 1}}')
    sim.run(args(tmp_path, "w", "--offline"), inbox)
    (cmd,) = [e for e in read_log(tmp_path, "w") if e["type"] == "user_command"]
    assert cmd["text"] == "" and cmd["text_original"]


def test_live_noise_does_not_change_the_world(tmp_path):
    inbox = sim.Inbox()
    inbox.add("or/sim/control", b'{"cmd": "noise", "params": {"temp_sd_c": 3, "dropout_prob": 0.5, "delay_ticks": 4}}')
    sim.run(args(tmp_path, "n", "--offline"), inbox)
    states = lambda events: [e["state"] for e in events if e["type"] == "state"]
    assert states(read_log(tmp_path, "n")) == states(run_offline(tmp_path, "bez", "--seed", "1"))


# --- rozmowy agentów w logu ---

def test_agent_messages_are_logged_before_actions(tmp_path):
    inbox = sim.Inbox()
    action = {"value": {"on": False}, "agent_id": "light_agent", "tick": 0, "reason": "r"}
    inbox.add("or/actuators/light_salon/set", json.dumps(action).encode())
    inbox.add("or/agents/coordinator/status", b'{"agent_id": "coordinator", "role": "coordinator", "status": "online"}')
    inbox.add("or/agents/light_agent/msg", agent_msg(1))
    inbox.add("or/agents/all/msg", b"nie json")
    inbox.add("or/agents/all/inne", b"{}")
    sim.run(args(tmp_path, "a", "--offline"), inbox)
    events = read_log(tmp_path, "a")
    first = [e for e in events if e.get("tick") == 0 and e["type"] in ("agent_msg", "agent_status", "action")]
    assert first == [
        {"type": "agent_status", "tick": 0, "sim_time": "2027-01-11T17:00:00",
         "agent_id": "coordinator", "status": "online"},
        {"type": "agent_msg", "tick": 0, "sim_time": "2027-01-11T17:00:00",
         "topic_agent": "light_agent", "msg": json.loads(agent_msg(1))},
        {"type": "agent_msg", "tick": 0, "sim_time": "2027-01-11T17:00:00",
         "topic_agent": "all", "msg": {"_raw": "nie json"}},
        first[3],
    ]
    assert first[3]["type"] == "action" and first[3]["accepted"]


def test_only_status_changes_are_logged():
    statuses = {}

    def status(agent, text):
        return sim.agent_event(f"or/agents/{agent}/status", json.dumps({"status": text}).encode(), statuses)

    assert status("coordinator", "online") == ("agent_status", {"agent_id": "coordinator", "status": "online"})
    assert status("coordinator", "online") is None
    assert status("light_agent", "online") is not None       # inny agent liczy się osobno
    assert status("coordinator", "offline")[1]["status"] == "offline"
    assert status("coordinator", "online")[1]["status"] == "online"


# --- własny transport ---

def test_transport_replaces_mqtt_without_waiting(tmp_path, monkeypatch):
    def no_sleep(seconds):
        raise AssertionError("przebieg z własnym transportem nie może czekać")

    def no_mqtt(*a):
        raise AssertionError("nie wolno łączyć się z brokerem")

    monkeypatch.setattr(sim.time, "sleep", no_sleep)
    monkeypatch.setattr(sim, "Mqtt", no_mqtt)
    made = []

    def transport(inbox, run_id):
        made.append(Bus(inbox, run_id))
        return made[-1]

    sim.run(args(tmp_path, "t"), transport=transport)
    (bus,) = made
    assert bus.run_id == "t" and bus.closed
    topics = [t for t, _, _ in bus.published]
    assert bus.published[0] == ("or/control", {"event": "start", "run_id": "t"}, 1)
    assert bus.published[-1] == ("or/control", {"event": "stop", "run_id": "t"}, 1)
    assert topics.count("or/clock") == 360 and topics.count("sim/truth/state") == 360
    assert not any(t.startswith("or/viewer") for t in topics)
    assert topics.count("or/user/command") == 1


def test_transport_without_agents_gives_the_same_log(tmp_path):
    sim.run(args(tmp_path, "t"), transport=Bus)
    offline = run_offline(tmp_path, "o", "--seed", "1")
    assert read_log(tmp_path, "t")[1:-1] == offline[1:-1]


def test_agent_conversation_through_transport(tmp_path):
    """Agent odpowiada na zegar: rozmowa i rozkaz z kroku t są w logu w kroku t+1, z ostatniego kroku przed run_end."""
    def react(inbox, topic, payload):
        if topic == "or/clock":
            tick = payload["tick"]
            inbox.add("or/agents/all/msg", agent_msg(tick, tick=tick))
            if tick in (10, 11):
                action = {"value": 23 if tick == 10 else 40, "agent_id": "heating_agent", "tick": tick, "reason": "r"}
                inbox.add("or/actuators/thermostat_salon/set", json.dumps(action).encode())

    buses = []

    def transport(inbox, run_id):
        buses.append(Bus(inbox, run_id, react))
        return buses[-1]

    sim.run(args(tmp_path, "t"), transport=transport)
    events = read_log(tmp_path, "t")
    messages = [(e["msg"]["tick"], e["tick"]) for e in events if e["type"] == "agent_msg"]
    assert messages == [(t, t + 1) for t in range(359)] + [(359, 359)]
    assert events[-1]["type"] == "run_end" and events[-2]["type"] == "agent_msg"
    acks = [(p["tick"], p["reason"]) for t, p, _ in buses[0].published if t == "or/actuators/thermostat_salon/ack"]
    assert acks == [(11, "ok"), (12, "out_of_range:setpoint")]


def test_local_bus_works_as_transport(tmp_path, monkeypatch):
    """Prawdziwa szyna z agents/mas: rozmowy, statusy i padnięcie agenta trafiają do logu."""
    monkeypatch.syspath_prepend(str(ROOT / "agents"))
    from mas.base import Agent
    from mas.local_bus import LocalBus

    class Talker(Agent):
        def on_decision(self, tick):
            self.send("inform", "all", {"type": "scene"}, "test")
            self.publish_action("thermostat_salon", 22, "test")

    cfg = json.loads((ROOT / "config/agents.json").read_text(encoding="utf-8"))

    def run(run_id):
        agents = [Talker("a", cfg), Talker("b", cfg)]
        sim.run(args(tmp_path, run_id), transport=lambda inbox, _: LocalBus(agents, inbox, {"b": 100}))
        return read_log(tmp_path, run_id)

    events = run("l")
    status = [(e["tick"], e["agent_id"], e["status"]) for e in events if e["type"] == "agent_status"]
    assert status == [(0, "a", "online"), (0, "b", "online"), (101, "b", "offline")]
    senders = [e["msg"]["sender"] for e in events if e["type"] == "agent_msg"]
    assert senders.count("a") == 72 and senders.count("b") == 20
    actions = [e for e in events if e["type"] == "action"]
    assert actions and all(e["accepted"] and e["latency_ticks"] == 1 for e in actions)


# --- losowe awarie ze scenariusza ---

def test_random_faults_from_scenario_in_run(tmp_path):
    scen = json.loads((ROOT / "scenarios/wieczor_filmowy.json").read_text(encoding="utf-8"))
    scen["random_faults"] = {"prob_per_tick": 0.05, "duration_ticks": [5, 10], "types": ["sensor_offline"]}
    path = tmp_path / "scen.json"
    path.write_text(json.dumps(scen), encoding="utf-8")
    events = run_offline(tmp_path, "r", "--scenario", str(path))
    starts = [e for e in events if e["type"] == "fault" and e["source"] == "random" and e["phase"] == "start"]
    assert starts and {e["fault"] for e in starts} == {"sensor_offline"}


def test_mqtt_subscribes_to_agent_topics(monkeypatch):
    import paho.mqtt.client as paho
    subscribed = []

    class Client:
        def __init__(self, *a, **kw):
            pass

        def connect(self, broker, port):
            pass

        def subscribe(self, topics):
            subscribed.extend(topics)

        def loop_start(self):
            pass

    monkeypatch.setattr(paho, "Client", Client)
    sim.Mqtt("localhost", 1883, "x", sim.Inbox())
    assert {("or/agents/+/msg", 1), ("or/agents/+/status", 1), ("or/actuators/+/set", 1)} <= set(subscribed)
