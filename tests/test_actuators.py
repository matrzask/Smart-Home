"""Testy aktuatorów: każdy powód odrzucenia z sekcji 8 specyfikacji i skutki akcji."""
import json
import random

import pytest

import actuators
from faults import Faults
from helpers import ROOT, make_world


@pytest.fixture(autouse=True)
def in_project_root(monkeypatch):
    monkeypatch.chdir(ROOT)


@pytest.fixture
def env():
    world, cfg = make_world()
    faults = Faults(world, cfg["sim"]["random_faults"], random.Random(0), [], world.actuator_ids())
    return world, faults


def send(env, actuator_id, payload, tick=10):
    world, faults = env
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return actuators.handle(world, faults, actuator_id, raw, tick)


def cmd(value, **extra):
    msg = {"value": value, "agent_id": "a1", "tick": 8, "reason": "test"}
    msg.update(extra)
    return msg


@pytest.mark.parametrize("actuator_id, payload, reason", [
    ("light_salon", b"{nie json", "invalid_json"),
    ("light_salon", b"[1, 2]", "invalid_json"),
    ("heater_salon", cmd(True), "unknown_actuator"),
    ("light_garaz", cmd({"on": True}), "unknown_room"),
    ("blinds_lazienka", cmd(50), "no_such_device"),
    ("thermostat_korytarz", cmd(21), "no_such_device"),
    ("audio_sypialnia", cmd({"on": True}), "no_such_device"),
    ("light_salon", {"value": {"on": True}, "reason": "x"}, "missing_field"),
    ("light_salon", {"value": {"on": True}, "agent_id": "a1"}, "missing_field"),
    ("light_salon", {"value": {"on": True}, "agent_id": "a1", "reason": "  "}, "missing_field"),
    ("light_salon", {"agent_id": "a1", "reason": "x"}, "invalid_value"),
    ("light_salon", cmd(True), "invalid_value"),
    ("light_salon", cmd({}), "invalid_value"),
    ("light_salon", cmd({"on": "tak"}), "invalid_value"),
    ("light_salon", cmd({"glow": 5}), "invalid_value"),
    ("light_salon", cmd({"color": "red"}), "invalid_value"),
    ("light_salon", cmd({"color": "#12345G"}), "invalid_value"),
    ("light_salon", cmd({"brightness": "50"}), "invalid_value"),
    ("light_salon", cmd({"brightness": 101}), "out_of_range"),
    ("light_salon", cmd({"brightness": -1}), "out_of_range"),
    ("blinds_salon", cmd(True), "invalid_value"),
    ("blinds_salon", cmd(150), "out_of_range"),
    ("thermostat_salon", cmd("21"), "invalid_value"),
    ("thermostat_salon", cmd(15.9), "out_of_range"),
    ("thermostat_salon", cmd(27), "out_of_range"),
    ("audio_salon", cmd({"scene": "disco"}), "invalid_value"),
    ("audio_salon", cmd({"volume": 120}), "out_of_range"),
])
def test_rejections(env, actuator_id, payload, reason):
    world, _ = env
    before = json.dumps(world.rooms)
    result = send(env, actuator_id, payload)
    assert (result["accepted"], result["reason"], result["effective"]) == (False, reason, False)
    assert json.dumps(world.rooms) == before        # odrzucona akcja nic nie zmienia


def test_validation_order_first_error_wins(env):
    # brak reason i jasność poza zakresem: wygrywa missing_field (pola przed wartością)
    assert send(env, "light_salon", {"value": {"brightness": 150}, "agent_id": "a1"})["reason"] == "missing_field"
    # nieistniejące urządzenie i brak pól: wygrywa no_such_device
    assert send(env, "blinds_lazienka", {"value": 50})["reason"] == "no_such_device"


def test_light_partial_update(env):
    world, _ = env
    lamp = world.rooms["salon"]["lamp"]
    assert send(env, "light_salon", cmd({"on": True, "brightness": 40, "color": "#FFAA00"}))["accepted"]
    assert lamp == {"on": True, "brightness": 40, "color": "#FFAA00"}
    send(env, "light_salon", cmd({"brightness": 20}))
    assert lamp == {"on": True, "brightness": 20, "color": "#FFAA00"}


def test_audio_blinds_thermostat_effects(env):
    world, _ = env
    send(env, "audio_salon", cmd({"on": True, "volume": 30, "scene": "movie"}))
    assert world.rooms["salon"]["audio"] == {"on": True, "volume": 30, "scene": "movie"}
    send(env, "blinds_salon", cmd(10))
    assert world.rooms["salon"]["blinds_target"] == 10 and world.rooms["salon"]["blinds_pos"] == 100
    send(env, "thermostat_salon", cmd(23.5))
    assert world.rooms["salon"]["setpoint_c"] == 23.5
    send(env, "thermostat_lazienka", cmd(16))           # granice zakresu są dozwolone
    send(env, "thermostat_lazienka", cmd(26))
    assert world.rooms["lazienka"]["setpoint_c"] == 26


def test_result_fields_and_latency(env):
    result = send(env, "light_salon", cmd({"on": True}), tick=10)
    assert result == {"actuator": "light_salon", "payload": cmd({"on": True}), "agent_id": "a1",
                      "accepted": True, "reason": "ok", "latency_ticks": 2, "effective": True}
    assert send(env, "light_salon", cmd({"on": True}, tick="8"))["latency_ticks"] is None
    assert send(env, "light_salon", {"value": {"on": True}, "agent_id": "a", "reason": "r"})["latency_ticks"] is None


def test_invalid_json_is_logged_raw(env):
    result = send(env, "light_salon", b"{nie json")
    assert result["payload"] == {"_raw": "{nie json"} and result["agent_id"] is None


def test_stuck_actuator_accepts_without_effect(env):
    world, faults = env
    faults.start("actuator_stuck", "light_salon", 10, 0)
    result = send(env, "light_salon", cmd({"on": True}))
    assert (result["accepted"], result["reason"], result["effective"]) == (True, "ok", False)
    assert world.rooms["salon"]["lamp"]["on"] is False


def test_ack_accepted(env):
    result = send(env, "light_salon", cmd({"on": True}), tick=10)
    assert actuators.ack(result, 10, "2027-01-11T17:10:00") == {
        "tick": 10, "sim_time": "2027-01-11T17:10:00", "agent_id": "a1", "request_tick": 8,
        "accepted": True, "reason": "ok"}


def test_ack_rejected_with_reason(env):
    result = send(env, "thermostat_salon", cmd(30), tick=10)
    msg = actuators.ack(result, 10, "t")
    assert (msg["accepted"], msg["reason"], msg["agent_id"]) == (False, "out_of_range", "a1")


def test_ack_invalid_json(env):
    msg = actuators.ack(send(env, "light_salon", b"{nie json"), 10, "t")
    assert (msg["accepted"], msg["reason"], msg["agent_id"], msg["request_tick"]) == (False, "invalid_json", None, None)


def test_ack_does_not_reveal_stuck_actuator(env):
    world, faults = env
    faults.start("actuator_stuck", "light_salon", 10, 0)
    msg = actuators.ack(send(env, "light_salon", cmd({"on": True})), 10, "t")
    assert msg["accepted"] is True and "effective" not in msg


def test_ack_request_tick_only_int(env):
    # tick jako tekst albo bool: w odpowiedzi null, tak jak latency_ticks w logu
    assert actuators.ack(send(env, "light_salon", cmd({"on": True}, tick="5")), 10, "t")["request_tick"] is None
    assert actuators.ack(send(env, "light_salon", cmd({"on": True}, tick=True)), 10, "t")["request_tick"] is None
