"""SafetyValidator: format, zakresy, wiek decyzji, priorytety i zasady bezpieczeństwa domu."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))

from mas.safety import SafetyValidator, compatible  # noqa: E402

CFG = json.loads((ROOT / "config/agents.json").read_text(encoding="utf-8"))
V = SafetyValidator(CFG)


def action(actuator_id="thermostat_salon", value=22, priority="comfort", reason="test", tick=10, **extra):
    return {"actuator_id": actuator_id, "value": value, "priority": priority, "reason": reason, "tick": tick, **extra}


def ctx(mode="OCCUPIED", claims=None, now=10, **room):
    return {"now": now, "claims": claims or {}, "rooms": {"salon": {"mode": mode, "window_open": False, **room}}}


def check(a, c=None):
    return V.check_action(a, c or ctx())


@pytest.mark.parametrize("a", [
    action(), action(value=16), action(value=26.0), action("blinds_salon", 0), action("blinds_salon", 100),
    action("light_pokoj_dziecka", {"on": True, "brightness": 20, "color": "#ffAA00"}),
    action("light_korytarz", {"on": False}), action("audio_salon", {"on": True, "volume": 40, "scene": "movie"}),
])
def test_good_action(a):
    assert check(a) == (True, "ok")


@pytest.mark.parametrize("a, code", [
    ("tekst", "invalid_value:action"),
    ({}, "missing_field:actuator_id"),
    (action(reason="  "), "missing_field:reason"),
    (action(reason=5), "invalid_value:reason"),
    (action(value=None), "missing_field:value"),
    (action(priority=None), "missing_field:priority"),
    (action(tick=None), "missing_field:tick"),
    (action(priority="pilne"), "invalid_value:priority"),
    (action(priority=["command"]), "invalid_value:priority"),
    (action("heater_salon"), "unknown_actuator:heater"),
    (action("light_garaz", {"on": True}), "unknown_room:garaz"),
    (action("thermostat_korytarz"), "no_such_device:thermostat_korytarz"),
    (action("audio_sypialnia", {"on": True}), "no_such_device:audio_sypialnia"),
    (action(value="22"), "invalid_value:setpoint"),
    (action(value=True), "invalid_value:setpoint"),
    (action("blinds_salon", [0]), "invalid_value:position"),
    (action("light_salon", 50), "invalid_value:value"),
    (action("light_salon", {}), "invalid_value:value"),
    (action("light_salon", {"glow": 1}), "invalid_value:glow"),
    (action("light_salon", {"on": 1}), "invalid_value:on"),
    (action("light_salon", {"on": True, "color": "red"}), "invalid_value:color"),
    (action("audio_salon", {"on": True, "scene": "party"}), "invalid_value:scene"),
    (action(tick="10"), "invalid_value:tick"),
    (action(tick=True), "invalid_value:tick"),
    (action(value=30), "out_of_range:setpoint"),
    (action(value=float("nan")), "out_of_range:setpoint"),
    (action("blinds_salon", -1), "out_of_range:position"),
    (action("light_salon", {"brightness": 101}), "out_of_range:brightness"),
    (action("audio_salon", {"volume": 200}), "out_of_range:volume"),
    (action(tick=7), "stale_decision:tick"),
    (action(tick=99), "invalid_value:tick"),
])
def test_bad_action(a, code):
    assert check(a) == (False, code)


def test_order_of_checks():
    # zły zakres i stary krok: ważniejszy jest zakres, bo po odświeżeniu rozkaz dalej byłby zły
    assert check(action(value=99, tick=0))[1] == "out_of_range:setpoint"
    claims = {"thermostat_salon": {"value": 24, "priority": "command", "until_tick": 50}}
    assert check(action(value=18, priority="energy", tick=0), ctx(claims=claims))[1] == "stale_decision:tick"
    assert check(action(value=18, priority="energy"), ctx(claims=claims))[1] == "priority_conflict:command"


def test_decision_age_limit():
    assert check(action(tick=8))[0]  # max_decision_age_ticks = 2
    assert not check(action(tick=7))[0]


def test_priorities():
    claims = {"light_salon": {"value": {"on": True, "brightness": 20}, "priority": "command", "until_tick": 50}}
    bright = {"on": True, "brightness": 70}
    for priority in ("comfort", "energy"):
        assert check(action("light_salon", bright, priority), ctx(claims=claims)) == (False, "priority_conflict:command")
    assert check(action("light_salon", bright, "command"), ctx(claims=claims))[0]  # równy: nowa komenda
    assert check(action("light_salon", bright, "safety"), ctx(claims=claims))[0]
    assert check(action("light_salon", {"on": True}, "comfort"), ctx(claims=claims))[0]  # zgodne z ustaleniem
    assert check(action("light_salon", bright, "comfort", tick=51), ctx(claims=claims, now=51))[0]  # wygasło


def test_compatible():
    assert compatible({"on": True}, {"on": True, "brightness": 70})
    assert compatible({"on": False}, {"on": False, "brightness": 70})
    assert compatible(22, 22.0)
    assert not compatible(0, 100)
    assert not compatible({"on": True}, {"on": False})
    assert not compatible({"on": True}, {"on": True, "brightness": 0})  # jasność 0 to obejście wyłączenia


@pytest.mark.parametrize("mode, priority, value, ok", [
    ("OCCUPIED", "energy", {"on": False}, False),
    ("MOVIE", "energy", {"on": False}, False),
    ("OCCUPIED", "energy", {"on": True, "brightness": 0}, False),
    ("OCCUPIED", "energy", {"on": True, "brightness": 10}, True),
    ("OCCUPIED", "command", {"on": False}, True),
    ("NIGHT", "energy", {"on": False}, True),
    ("EMPTY", "energy", {"on": False}, True),
])
def test_light_off_occupied(mode, priority, value, ok):
    expected = (True, "ok") if ok else (False, "unsafe:light_off_occupied")
    assert check(action("light_salon", value, priority), ctx(mode)) == expected


def test_setpoint_occupied():
    low = action(value=18, priority="energy")
    for mode in ("OCCUPIED", "MOVIE", "NIGHT"):
        assert check(low, ctx(mode)) == (False, "unsafe:setpoint_occupied")
    assert check(low, ctx("EMPTY"))[0]
    assert check(action(value=19, priority="energy"))[0]
    assert check(action(value=17, priority="command"))[0]
    assert check(low, ctx(window_open=True))[0]  # otwarte okno: nie grzejemy ulicy


def test_setpoint_night():
    assert check(action(value=25), ctx("NIGHT")) == (False, "unsafe:setpoint_night")
    assert check(action(value=24), ctx("NIGHT"))[0]
    assert check(action(value=25, priority="command"), ctx("NIGHT"))[0]
    assert check(action(value=25), ctx("OCCUPIED"))[0]


def test_unknown_room_state_is_not_an_error():
    assert V.check_action(action(value=17, priority="energy"), {"now": 10, "claims": {}, "rooms": {}})[0]


@pytest.mark.parametrize("data, code", [
    (None, "invalid_json"), ([action()], "invalid_json"), ({}, "missing_field:actions"),
    ({"actions": "brak"}, "invalid_value:actions"),
])
def test_bad_proposal(data, code):
    assert V.check_proposal(data, ctx()) == ([], [(data, code)])


def test_proposal_keeps_good_actions():
    good, bad_range = action(), action("blinds_salon", 300)
    twice = action(value=20)
    assert V.check_proposal({"actions": [good, bad_range, twice, 7]}, ctx()) == (
        [good], [(bad_range, "out_of_range:position"), (twice, "invalid_value:duplicate"), (7, "invalid_value:action")])
    assert V.check_proposal({"actions": []}, ctx()) == ([], [])


def test_stateless():
    a, c = action(value=18, priority="energy"), ctx()
    before = json.dumps([a, c])
    assert check(a, c) == check(a, c)
    assert json.dumps([a, c]) == before


def test_clamp():
    assert V.clamp("thermostat_salon", 40) == 26
    assert V.clamp("light_salon", {"on": True, "brightness": 140}) == {"on": True, "brightness": 100}
    assert V.clamp("blinds_salon", 50) == 50


def test_codes_match_simulator():
    """Ten sam błąd ma ten sam kod w walidatorze i w symulatorze."""
    import sim  # noqa: F401  (ścieżka symulatora z conftest)
    import actuators
    for value, kind in [("x", "thermostat"), (40, "thermostat"), ({}, "light"), ({"glow": 1}, "light"),
                        ({"brightness": 200}, "light"), ({"scene": "party"}, "audio"), (True, "blinds"), (-5, "blinds")]:
        with pytest.raises(actuators.Rejected) as e:
            actuators.check_types(kind, value)
            actuators.check_range(kind, value)
        assert check(action(f"{kind}_salon", value)) == (False, str(e.value))


def test_safety_light_claim_allows_brighter_command():
    """Nocne światło w korytarzu (bezpieczeństwo) to minimum jasności: komenda o jaśniejsze go nie łamie."""
    from mas.safety import respects
    claim = {"value": {"on": True, "brightness": 20}, "priority": "safety", "until_tick": 50}
    assert respects(claim, {"on": True, "brightness": 80})
    assert respects(claim, {"on": True})
    assert not respects(claim, {"on": True, "brightness": 10})
    assert not respects(claim, {"on": False})
    command = {**claim, "priority": "command"}  # scena filmowa: przyciemnienie jest celem, nie minimum
    assert not respects(command, {"on": True, "brightness": 80})
