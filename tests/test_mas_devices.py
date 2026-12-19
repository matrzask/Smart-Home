"""Agenci urządzeń: reguły (policies/device_rules.py) i droga rozkazu od propozycji do potwierdzenia."""
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))

from mas import messages as m  # noqa: E402
from mas.base import Agent, hhmm  # noqa: E402
from mas.device_agent import AGENTS, AudioAgent, BlindsAgent, HeatingAgent, LightAgent, meets  # noqa: E402
from mas.house import CONFIRM_SENSOR, DEVICE_AGENT, DEVICES, ROOMS, split_actuator  # noqa: E402
from mas.local_bus import LocalBus  # noqa: E402
from mas.policies import make_policy  # noqa: E402

CFG = json.loads((ROOT / "config/agents.json").read_text(encoding="utf-8"))
DEV = CFG["mas"]["device"]


def room_state(mode="OCCUPIED", **kw):
    return {"mode": mode, "p_occupied": 0.9, "empty_ticks": 0, "temp_c": 21.0, "temp_status": "ok", "temp_age": 1,
            "motion_status": "ok", "lux": 200.0, "lux_status": "ok", "window_open": False, "door_open": False,
            "window_open_ticks": 0, **kw}


# ---------------------------------------------------------------------------- reguły

def decide(role, room, state, value, at="18:00", others=None):
    """Decyzja dla jednego urządzenia: (wartość, priorytet) albo None. W reszcie domu domyślnie ktoś jest."""
    rooms = {r: dict(others or room_state()) for r in ROOMS}
    rooms[room] = state
    kind = {agent: k for k, agent in DEVICE_AGENT.items()}[role]
    beliefs = {"tick": 100, "sim_time": f"2027-01-11T{at}:00", "minute": hhmm(at), "rooms": rooms,
               "devices": {f"{kind}_{room}": {"value": value, "status": "ok"}}}
    json.dumps(beliefs)  # beliefs muszą dać się zapisać (faza 4)
    for action in make_policy(role, CFG).decide(beliefs)["actions"]:
        if action["actuator_id"] == f"{kind}_{room}":
            assert action["reason"]
            return action["value"], action["priority"]
    return None


EMPTY_HOUSE = room_state("EMPTY", empty_ticks=40)


@pytest.mark.parametrize("state, value, at, expected", [
    (room_state("EMPTY", temp_c=13.5, empty_ticks=99), 16, "12:00", (20.5, "safety")),
    (room_state("OCCUPIED", temp_c=13.5), 17, "18:00", (22.5, "safety")),             # nie mniej niż komfort
    (room_state(temp_c=13.5, window_open=True, window_open_ticks=9), 17, "18:00", (18.0, "safety")),
    (room_state("OCCUPIED", temp_c=13.5, temp_status="frozen"), 22.5, "18:00", None),  # niewiarygodny odczyt
    (room_state(window_open=True, window_open_ticks=3), 22.5, "18:00", (16.0, "energy")),
    (room_state(window_open=True, window_open_ticks=2), 22.5, "18:00", None),
    (room_state("UNKNOWN"), 17, "18:00", (21.0, "comfort")),
    (room_state("NIGHT"), 22.5, "23:00", (20.0, "comfort")),
    (room_state("NIGHT"), 22.5, "20:45", (21.5, "comfort")),                          # dziecko śpi od 20:30
    (room_state("NIGHT"), 20, "06:30", (21.5, "comfort")),
    (room_state(), 21, "12:00", (21.75, "comfort")),
    (room_state(), 21, "18:00", (22.5, "comfort")),
    (room_state("MOVIE"), 21, "18:00", (22.5, "comfort")),
    (room_state(), 21, "23:00", (20.0, "comfort")),
    (room_state(), 22.3, "18:00", None),                                              # zmiana mniejsza niż 0,25
    (room_state(), None, "18:00", (22.5, "comfort")),                                 # nastawa nieznana
    (room_state("EMPTY", empty_ticks=10), 22.5, "18:00", (20.5, "energy")),
    (room_state("EMPTY", empty_ticks=9), 22.5, "18:00", None),
    (room_state("EMPTY", empty_ticks=40), 22.5, "23:00", (20.0, "energy")),           # nie cieplej niż zajęty
])
def test_heating_rules(state, value, at, expected):
    assert decide("heating_agent", "salon", state, value, at) == expected


def test_heating_empty_house():
    assert decide("heating_agent", "salon", EMPTY_HOUSE, 21, "12:00", EMPTY_HOUSE) == (17.0, "energy")
    assert decide("heating_agent", "salon", EMPTY_HOUSE, 21, "12:00") == (20.5, "energy")  # ktoś jest w domu
    just_left = room_state("EMPTY", empty_ticks=29)
    assert decide("heating_agent", "salon", EMPTY_HOUSE, 21, "12:00", just_left) == (20.5, "energy")


def test_hall_does_not_decide_about_empty_house():
    rooms = {r: dict(EMPTY_HOUSE) for r in ROOMS}
    beliefs = {"minute": 720, "rooms": rooms, "devices": {}}
    policy = make_policy("heating_agent", CFG)
    rooms["korytarz"] = room_state("OCCUPIED")  # fałszywy alarm w korytarzu nie odwołuje oszczędzania
    assert {a["value"] for a in policy.decide(beliefs)["actions"]} == {17.0}
    rooms["kuchnia"] = room_state("UNKNOWN")    # o kuchni nic nie wiemy, więc dom nie jest pusty
    assert 17.0 not in {a["value"] for a in policy.decide(beliefs)["actions"]}


ON, DIM, OFF = {"on": True, "brightness": 80}, {"on": True, "brightness": 20}, {"on": False}
COMFORT = ({"on": True, "brightness": 70}, "comfort")


@pytest.mark.parametrize("room, state, value, at, expected", [
    ("korytarz", room_state(lux=0.0), OFF, "23:00", (DIM, "safety")),
    ("korytarz", room_state(lux=0.0), ON, "23:00", None),
    ("korytarz", room_state("EMPTY", empty_ticks=3), DIM, "02:00", (OFF, "energy")),
    ("korytarz", room_state("EMPTY", empty_ticks=2), DIM, "02:00", None),
    ("korytarz", room_state(lux=0.0), OFF, "19:00", None),
    ("korytarz", room_state("EMPTY", empty_ticks=3), ON, "19:00", (OFF, "energy")),
    ("salon", room_state("EMPTY", empty_ticks=3), ON, "19:00", (OFF, "energy")),
    ("salon", room_state("EMPTY", empty_ticks=2), ON, "19:00", None),
    ("salon", room_state("EMPTY", empty_ticks=30), OFF, "19:00", None),
    ("pokoj_dziecka", room_state("NIGHT"), ON, "21:00", (OFF, "energy")),
    ("pokoj_dziecka", room_state("NIGHT", lux=0.0), OFF, "21:00", None),
    ("salon", room_state(lux=30.0), OFF, "19:00", COMFORT),
    ("salon", room_state(lux=30.0, lux_status="offline"), OFF, "19:00", None),
    ("salon", room_state(lux=100.0), OFF, "12:00", None),
    ("salon", room_state(lux=60.0), DIM, "19:00", None),              # nie podbijamy przyciemnionej lampy
    ("salon", room_state("MOVIE", lux=60.0), DIM, "19:00", COMFORT),  # a w filmie konflikt ma być widoczny
    ("salon", room_state("MOVIE", lux=60.0), ON, "19:00", None),
    ("salon", room_state("UNKNOWN", lux=30.0), ON, "19:00", None),
])
def test_light_rules(room, state, value, at, expected):
    assert decide("light_agent", room, state, value, at) == expected


@pytest.mark.parametrize("state, value, at, expected", [
    (room_state(), 0, "07:00", (100, "comfort")),
    (room_state(), 100, "12:00", None),
    (room_state("NIGHT"), 0, "07:30", None),
    (room_state(), 100, "17:30", (0, "comfort")),
    (room_state("EMPTY"), 100, "03:00", (0, "comfort")),
    (room_state(temp_c=24.5), 100, "12:00", (40, "comfort")),
    (room_state(temp_c=24.5, temp_status="stale"), 100, "12:00", None),
    (room_state(temp_c=23.9), 40, "12:00", None),                     # histereza
    (room_state(temp_c=23.5), 40, "12:00", (100, "comfort")),
    (room_state(temp_c=24.5), 0, "19:00", None),
])
def test_blinds_rules(state, value, at, expected):
    assert decide("blinds_agent", "salon", state, value, at) == expected


def test_audio_rules():
    playing = {"on": True, "volume": 40}
    assert decide("audio_agent", "salon", room_state("EMPTY", empty_ticks=10), playing) == (OFF, "energy")
    assert decide("audio_agent", "salon", room_state("EMPTY", empty_ticks=9), playing) is None
    assert decide("audio_agent", "salon", room_state("EMPTY", empty_ticks=99), OFF) is None
    assert decide("audio_agent", "salon", room_state("MOVIE"), playing) is None


# ---------------------------------------------------------------------------- agent krok po kroku

class Home:
    """Atrapa symulatora i koordynatora wokół jednego agenta urządzeń, zbudowana na handle().

    Kolejność jak w sim.py: w kroku najpierw rozkazy i ack, potem zegar, na końcu czujniki."""

    def __init__(self, cls, at="18:00", coordinator="accept", values=None, mode="OCCUPIED", **state):
        self.agent = cls(copy.deepcopy(CFG))
        self.kind, self.tick, self.minute = self.agent.kind, 0, hhmm(at)
        self.state = {f"{self.kind}_{r}": v for r, v in (values or {}).items()}
        self.rooms = {r: room_state(mode, **state) for r in ROOMS}
        self.coordinator = coordinator     # "accept", "reject", "silent", "dead"
        self.stuck, self.no_confirm, self.answers = set(), set(), {}  # answers: co odpowie ack zamiast "ok"
        self.delay, self.queue = 0, []
        self.orders, self.messages, self.inbox = [], [], []
        self.handle(m.T_CONTROL, {"event": "start", "run_id": "t"})
        self.handle(m.status_topic("coordinator"), {"status": "online"})
        if coordinator == "dead":
            self.handle(m.status_topic("coordinator"), {"status": "offline"})

    def handle(self, topic, data):
        for out_topic, payload, qos in self.agent.handle(topic, json.loads(json.dumps(data))):
            assert qos == 1
            if out_topic.endswith("/set"):
                self.orders.append((self.tick, out_topic.split("/")[2], payload["value"], payload["reason"]))
                self.inbox.append((out_topic.split("/")[2], payload))
                continue
            assert m.check(payload) is None
            self.messages.append(payload)
            if payload["performative"] == "propose" and self.coordinator in ("accept", "reject"):
                self.say(self.coordinator, {**payload["content"], "type": "decision", "conflict": None},
                         cid=payload["conversation_id"])

    def say(self, performative, content, sender="coordinator", cid="c1", tick=None):
        self.handle(m.msg_topic(self.agent.id), m.build(performative, sender, self.agent.id, content,
                                                        self.tick if tick is None else tick, "test", cid))

    def settings(self, *actions, sender="coordinator", scene=None, ttl=100, **kw):
        """actions: (actuator_id, wartość, priorytet). Zwraca odpowiedź agenta."""
        self.say("request", {"type": "settings", "scene": scene, "room": "salon", "actions": [
            {"actuator_id": a, "value": v, "priority": p, "ttl_ticks": ttl, "reason": "komenda"}
            for a, v, p in actions]}, sender=sender, **kw)
        return self.messages[-1]

    def step(self, n=1):
        for _ in range(n):
            self._step()
            self.tick += 1
        return self

    def _step(self):
        orders, self.inbox = self.inbox, []
        for actuator_id, payload in orders:
            reason = self.answers.get(actuator_id, "ok")
            reason = reason(payload["value"]) if callable(reason) else reason
            if reason == "ok" and actuator_id not in self.stuck:
                old, value = self.state.get(actuator_id), payload["value"]
                self.state[actuator_id] = {**(old or {}), **value} if isinstance(value, dict) else value
            self.handle(m.ack_topic(actuator_id), {
                "tick": self.tick, "agent_id": self.agent.id, "request_tick": payload["tick"],
                "accepted": reason == "ok", "reason": reason})
        minute = (self.minute + self.tick) % 1440
        self.handle(m.T_CLOCK, {"tick": self.tick, "sim_time": f"2027-01-11T{minute // 60:02}:{minute % 60:02}:00"})
        for room, state in self.rooms.items():
            if state is not None:
                self.handle(m.T_ALL_MSG, m.build("inform", f"room_agent_{room}", "all",
                                                 {"type": "room_state", "room": room, **state}, self.tick, "x", "r"))
        for actuator_id, value in self.state.items():
            if isinstance(value, dict):
                value = value.get("brightness", value.get("volume", 100)) if value["on"] else 0
            if actuator_id not in self.no_confirm:
                self.queue.append((self.tick + self.delay, self.tick, actuator_id, value))
        for _, measured, actuator_id, value in [q for q in self.queue if q[0] == self.tick]:
            room = split_actuator(actuator_id)[1]
            self.handle(m.sensor_topic(f"{CONFIRM_SENSOR[self.kind]}_{room}"), {"tick": measured, "value": value})
        self.queue = [q for q in self.queue if q[0] > self.tick]

    def of_type(self, kind):
        return [x["content"] for x in self.messages if x["content"]["type"] == kind]

    def sent_to(self, actuator_id):
        return [(tick, value) for tick, a, value, _ in self.orders if a == actuator_id]


def blinds(salon=100, **kw):
    """Agent rolet wieczorem: rolety w salonie są odsłonięte, reszta już opuszczona."""
    return Home(BlindsAgent, values={**{r: 0 for r in DEVICES["blinds"]}, "salon": salon}, **kw)


def heating(**kw):
    """Agent ogrzewania, wszędzie wieczorna nastawa."""
    return Home(HeatingAgent, values={r: 22.5 for r in DEVICES["thermostat"]}, **kw)


def test_proposal_then_order_then_silence():
    h = blinds().step(40)
    assert h.of_type("proposal") == [{"type": "proposal", "actuator_id": "blinds_salon", "value": 0,
                                      "priority": "comfort"}]
    assert h.sent_to("blinds_salon") == [(5, 0)]  # decyzja w kroku 5, a potem nie ma czego zmieniać
    assert h.of_type("device_fault") == []


def test_rejected_proposal_waits():
    h = blinds(coordinator="reject").step(DEV["reject_backoff_ticks"] + 10)
    ticks = [x["tick"] for x in h.messages if x["performative"] == "propose"]
    assert ticks == [5, 5 + DEV["reject_backoff_ticks"]]
    assert h.orders == []


def test_scene_end_shortens_waiting():
    h = blinds(coordinator="reject").step(7)
    h.say("inform", {"type": "scene", "room": "kuchnia", "scene": None})
    h.step(5)
    assert len(h.of_type("proposal")) == 1
    h.say("inform", {"type": "scene", "room": "salon", "scene": None})
    h.step(5)
    assert len(h.of_type("proposal")) == 2


def test_settings_executed_at_once():
    h = Home(LightAgent, values={r: dict(ON) for r in ROOMS}).step(8)
    reply = h.settings(("light_salon", DIM, "command"), scene="MOVIE")
    assert h.orders[-1][:3] == (8, "light_salon", DIM)
    assert (reply["performative"], reply["conversation_id"], reply["receiver"]) == ("accept", "c1", "coordinator")
    assert reply["content"] == {"type": "settings_result", "accepted": ["light_salon"], "rejected": []}
    assert h.agent.claims["light_salon"] == {"value": DIM, "priority": "command", "until_tick": 107,
                                             "source": "scena MOVIE"}  # zegar agenta stoi na 7


def test_settings_already_in_place_are_accepted_without_order():
    h = Home(LightAgent, values={"salon": dict(DIM)}).step(3)
    assert h.settings(("light_salon", DIM, "command"))["content"]["accepted"] == ["light_salon"]
    assert h.settings(("light_salon", {"on": True}, "command"))["performative"] == "accept"
    assert h.orders == []


def test_same_settings_twice_give_one_order():
    h = Home(LightAgent, values={"salon": dict(OFF)}).step(3)
    h.settings(("light_salon", DIM, "command"))
    h.settings(("light_salon", DIM, "command"))
    assert len(h.orders) == 1


def test_command_not_skipped_on_old_confirmation():
    h = Home(LightAgent, values={"salon": dict(DIM)}).step(3)
    h.no_confirm.add("light_salon")
    h.step(DEV["room_state_stale_ticks"] + 2)
    h.settings(("light_salon", DIM, "command"))
    assert len(h.orders) == 1


def test_settings_partly_bad():
    h = Home(LightAgent, values={"salon": dict(OFF)}).step(3)
    reply = h.settings(("light_salon", DIM, "command"), ("light_kuchnia", {"brightness": 300}, "command"),
                       ("blinds_salon", 0, "command"))
    assert reply["performative"] == "accept"
    assert reply["content"]["rejected"] == [
        {"actuator_id": "light_kuchnia", "reason": "out_of_range:brightness"},
        {"actuator_id": "blinds_salon", "reason": "no_such_device:blinds_salon"}]
    assert h.of_type("device_fault") == [{"type": "device_fault", "actuator_id": "light_kuchnia",
                                          "status": "rejected", "detail": "out_of_range:brightness"}]
    assert len(h.orders) == 1


@pytest.mark.parametrize("actions", [None, "x", [], [5], [{"actuator_id": "light_salon"}]])
def test_bad_settings_are_rejected(actions):
    h = Home(LightAgent, values={"salon": dict(OFF)}).step(3)
    h.say("request", {"type": "settings", "scene": None, "room": "salon", "actions": actions})
    assert h.messages[-1]["performative"] == "reject" and h.messages[-1]["content"]["accepted"] == []
    assert h.orders == []


def test_old_settings_are_rejected():
    h = Home(LightAgent, values={"salon": dict(OFF)}).step(10)
    reply = h.settings(("light_salon", DIM, "command"), tick=2)
    assert reply["content"]["rejected"] == [{"actuator_id": "light_salon", "reason": "stale_decision:tick"}]


# --- odrzucenia przez symulator ---

def without_validator(h):
    """Nasz walidator zwykle zatrzyma zły zakres sam. Tu udajemy, że zakres w symulatorze jest węższy."""
    h.agent.validator.check_proposal = lambda data, ctx: (data["actions"], [])
    h.agent.validator.check_action = lambda action, ctx: (True, "ok")
    return h


def test_out_of_range_is_clamped_once():
    h = without_validator(heating().step(3))
    h.answers["thermostat_salon"] = lambda v: "out_of_range:setpoint" if v > 26 else "ok"
    h.settings(("thermostat_salon", 30, "command"))
    h.step(2)
    assert [v for _, v in h.sent_to("thermostat_salon")] == [30, 26]
    assert h.agent.claims["thermostat_salon"]["value"] == 26
    assert h.state["thermostat_salon"] == 26


def test_clamped_value_rejected_too_ends_the_story():
    h = without_validator(heating().step(3))
    h.answers["thermostat_salon"] = "out_of_range:setpoint"
    h.settings(("thermostat_salon", 30, "command"))
    h.step(100)
    assert [v for _, v in h.sent_to("thermostat_salon")] == [30, 26]
    assert [f["status"] for f in h.of_type("device_fault")] == ["rejected"]


@pytest.mark.parametrize("reason", ["no_such_device:blinds_salon", "invalid_value:position", "out_of_range:position",
                                    "cos_nowego"])
def test_same_bad_order_is_never_repeated(reason):
    h = blinds()
    h.answers["blinds_salon"] = reason
    h.step(200)
    assert h.sent_to("blinds_salon") == [(5, 0)]
    assert h.of_type("device_fault") == [{"type": "device_fault", "actuator_id": "blinds_salon",
                                          "status": "rejected", "detail": reason}]
    reply = h.settings(("blinds_salon", 0, "command"))
    assert reply["content"]["rejected"][0]["reason"] == "already_rejected:blinds_salon"


def test_stale_own_order_is_decided_again():
    h = blinds()
    h.answers["blinds_salon"] = "stale_command:tick"
    h.step(8)
    h.answers.clear()
    h.step(20)
    assert h.sent_to("blinds_salon") == [(5, 0), (10, 0)]
    assert h.of_type("device_fault") == []


def test_stale_command_is_repeated_while_it_holds():
    h = blinds(salon=0).step(7)
    h.answers["blinds_salon"] = "stale_command:tick"
    h.settings(("blinds_salon", 50, "command"))
    h.step(2)
    h.answers.clear()
    h.coordinator = "reject"  # komenda obowiązuje, więc koordynator odrzuca wieczorną regułę
    h.step(20)
    assert h.sent_to("blinds_salon") == [(7, 50), (10, 50)]


def test_new_run_forgets_everything():
    h = blinds().step(8)
    h.handle(m.T_CONTROL, {"event": "start", "run_id": "t2"})
    assert (h.agent.known, h.agent.pending, h.agent.claims, h.agent.rooms) == ({}, {}, {}, {})


# --- zablokowane urządzenie ---

def test_stuck_blinds_are_reported_and_tried_once_after_break():
    h = blinds()
    h.stuck.add("blinds_salon")
    h.step(90)
    assert [f["status"] for f in h.of_type("device_fault")] == ["stuck"]  # zgłoszone raz
    ticks = [t for t, _ in h.sent_to("blinds_salon")]
    # próba, ponowienie po confirm_ticks, a dalej po jednej próbie na przerwę
    assert DEV["confirm_ticks"] <= ticks[1] - ticks[0] <= DEV["confirm_ticks"] + 2
    gaps = [b - a for a, b in zip(ticks[1:], ticks[2:])]
    assert gaps and min(gaps) >= DEV["fault_backoff_ticks"]
    assert h.agent.beliefs()["devices"]["blinds_salon"]["status"] == "stuck"
    h.stuck.clear()
    h.step(45)
    assert [f["status"] for f in h.of_type("device_fault")] == ["stuck", "ok"]
    assert h.state["blinds_salon"] == 0


def test_stuck_device_refuses_commands_during_break():
    h = blinds()
    h.stuck.add("blinds_salon")
    h.step(25)
    assert h.settings(("blinds_salon", 50, "command"))["content"]["rejected"] == [
        {"actuator_id": "blinds_salon", "reason": "actuator_stuck:blinds_salon"}]


def test_command_is_repeated_after_break():
    h = blinds(salon=0, coordinator="reject").step(7)
    h.stuck.add("blinds_salon")
    h.settings(("blinds_salon", 50, "command"))
    h.step(20)
    h.stuck.clear()
    h.step(40)
    assert h.state["blinds_salon"] == 50
    assert [f["status"] for f in h.of_type("device_fault")] == ["stuck", "ok"]


def test_delayed_confirmation_is_not_a_fault():
    h = blinds()
    h.delay = 3
    h.step(60)
    assert len(h.sent_to("blinds_salon")) == 1
    assert h.of_type("device_fault") == []


def test_older_confirmation_after_newer_is_ignored():
    h = blinds()
    h.delay = 3
    h.step(9)
    h.delay = 0  # opóźnienie skrócone na żywo: pomiary sprzed rozkazu dochodzą po nowszych
    h.step(30)
    assert len(h.sent_to("blinds_salon")) == 1
    assert h.agent.known["blinds_salon"] == (0, 38)


def test_silent_confirmation_sensor_is_not_a_device_fault():
    h = blinds().step(5)
    h.no_confirm.add("blinds_salon")
    h.step(DEV["confirm_give_up_ticks"] + 3)
    assert h.of_type("device_fault") == []
    assert h.agent.pending == {}


def test_moving_blinds_are_not_stuck():
    h = blinds().step(5)
    h.stuck.add("blinds_salon")  # atrapa nie rusza rolet sama, położenie ustawiamy ręcznie: 50% na krok
    h.step()
    for position in (50, 0):
        h.state["blinds_salon"] = position
        h.step()
    h.step(30)
    assert len(h.orders) == 1 and h.of_type("device_fault") == []


# --- domownik przy termostacie ---

def test_manual_thermostat_change_is_respected():
    h = heating().step(12)
    assert h.orders == []
    h.state["thermostat_salon"] = 24
    h.step(2)
    hold = CFG["mas"]["heating"]["manual_hold_ticks"]
    assert h.of_type("manual_change") == [{"type": "manual_change", "actuator_id": "thermostat_salon", "value": 24,
                                           "ttl_ticks": hold}]
    claim = h.agent.claims["thermostat_salon"]
    assert (claim["value"], claim["priority"], claim["until_tick"]) == (24, "command", 12 + hold)


def test_own_change_is_not_manual():
    h = Home(HeatingAgent, values={r: 18 for r in DEVICES["thermostat"]})
    h.delay = 3
    h.step(60)
    assert len(h.orders) == len(DEVICES["thermostat"])
    assert h.of_type("manual_change") == []


def test_manual_change_holds_without_coordinator():
    h = heating(coordinator="dead").step(3)
    h.state["thermostat_salon"] = 24
    h.step(100)
    assert h.orders == [] and h.messages == []
    h.step(40)
    assert h.sent_to("thermostat_salon")[0][1] == 22.5  # po manual_hold_ticks wraca automat


def test_light_switched_by_hand_is_not_a_command():
    h = Home(LightAgent, values={"salon": dict(ON)}).step(3)
    h.state["light_salon"] = dict(OFF)
    h.step(3)
    assert h.of_type("manual_change") == [] and h.agent.claims == {}


# --- brak koordynatora ---

def test_dead_coordinator_agent_acts_alone():
    h = blinds(coordinator="dead").step(20)
    assert h.sent_to("blinds_salon") == [(5, 0)]
    assert h.orders[0][3].endswith("(bez koordynatora)")
    assert h.messages == []


def test_silent_coordinator_agent_acts_after_timeout():
    h = blinds(coordinator="silent").step(20)
    assert len(h.of_type("proposal")) == 1
    assert h.sent_to("blinds_salon") == [(5 + CFG["mas"]["reply_timeout_ticks"] + 1, 0)]


def test_proposal_no_longer_wanted_is_dropped_after_timeout():
    h = Home(LightAgent, coordinator="silent", values={"salon": dict(OFF)})
    h.rooms["salon"]["lux"] = 10.0
    h.step(6)
    assert len(h.of_type("proposal")) == 1
    h.rooms["salon"]["lux"] = 300.0  # w międzyczasie zrobiło się jasno
    h.step(6)
    assert h.orders == []


def test_remembered_command_wins_without_coordinator():
    h = blinds(salon=0).step(7)
    h.settings(("blinds_salon", 100, "command"), ttl=40)
    h.handle(m.status_topic("coordinator"), {"status": "offline"})
    h.step(35)
    assert h.sent_to("blinds_salon") == [(7, 100)]  # wieczorna reguła nie rusza rolet
    h.step(15)
    assert h.sent_to("blinds_salon")[1][1] == 0     # ustalenie wygasło


def test_settings_straight_from_command_agent():
    h = blinds(salon=0, coordinator="dead").step(7)
    reply = h.settings(("blinds_salon", 100, "command"), sender="command_agent")
    assert reply["receiver"] == "command_agent" and reply["performative"] == "accept"
    # słabsze ustawienie nie łamie komendy
    reply = h.settings(("blinds_salon", 0, "comfort"), sender="command_agent")
    assert reply["content"]["rejected"][0]["reason"] == "priority_conflict:command"


def test_accept_from_coordinator_overrides_old_claim():
    # „wróć do automatu” kasuje ustalenie u koordynatora, więc jego zgoda jest ważniejsza niż nasza pamięć
    h = blinds(salon=0).step(7)
    h.settings(("blinds_salon", 100, "command"))
    h.step(10)
    assert h.state["blinds_salon"] == 0
    assert h.agent.claims == {}


def test_claims_given_back_to_restarted_coordinator():
    h = blinds(salon=0, coordinator="reject").step(7)
    h.settings(("blinds_salon", 100, "command"), scene="MOVIE")
    h.handle(m.status_topic("coordinator"), {"status": "offline"})
    h.step(3)
    h.handle(m.status_topic("coordinator"), {"status": "online"})
    assert h.messages[-1]["receiver"] == "coordinator"
    assert h.messages[-1]["content"] == {"type": "claims", "claims": [
        {"actuator_id": "blinds_salon", "value": 100, "priority": "command", "until_tick": 106,
         "source": "scena MOVIE"}]}


def test_late_accept_is_ignored():
    h = blinds(coordinator="silent").step(12)
    proposal = next(x for x in h.messages if x["performative"] == "propose")
    h.say("accept", {**proposal["content"], "type": "decision", "conflict": None}, cid=proposal["conversation_id"])
    assert len(h.orders) == 1


# --- brak wiedzy o pokoju ---

def test_no_decisions_before_first_room_state():
    h = Home(HeatingAgent, values={r: 18 for r in DEVICES["thermostat"]})
    h.rooms = {r: None for r in ROOMS}
    h.step(DEV["room_state_stale_ticks"])
    assert h.messages == []
    h.step(6)
    assert {p["value"] for p in h.of_type("proposal")} == {CFG["mas"]["heating"]["unknown_c"]}


def test_silent_room_agent_stops_saving():
    h = Home(HeatingAgent, at="12:00", mode="EMPTY", empty_ticks=60,
             values={r: 17.0 for r in DEVICES["thermostat"]}).step(6)
    assert h.orders == []
    h.rooms["salon"] = None
    h.step(20)
    assert h.sent_to("thermostat_salon")[0][1] == CFG["mas"]["heating"]["unknown_c"]


def test_dead_room_agent_means_unknown_at_once():
    h = Home(LightAgent, mode="EMPTY", empty_ticks=0, values={"salon": dict(ON)}).step(3)
    h.handle(m.status_topic("room_agent_salon"), {"status": "offline"})
    h.rooms["salon"] = None
    h.step(20)
    assert h.agent.known_rooms()["salon"]["mode"] == "UNKNOWN"
    assert h.orders == []  # nie gasimy światła, gdy nie wiemy, czy ktoś jest


def test_room_state_ages_between_messages():
    h = Home(AudioAgent, mode="EMPTY", empty_ticks=4).step(1)
    h.rooms = {r: None for r in ROOMS}
    h.step(4)
    assert h.agent.known_rooms()["salon"]["empty_ticks"] == 4 + 4


def test_open_window_is_counted_by_the_agent():
    h = heating().step(6)
    h.rooms["salon"]["window_open"] = True
    h.step(8)
    assert h.sent_to("thermostat_salon") == [(10, 16.0)]  # okno otwarte od kroku 6


def test_classes_and_ids():
    assert set(AGENTS) == set(DEVICE_AGENT.values())
    for agent_id, cls in AGENTS.items():
        agent = cls(CFG)
        assert agent.id == agent.role == agent_id
        topics = [t for t, _ in agent.subscriptions()]
        assert len(topics) == len(set(topics)) and not any("truth" in t for t in topics)


def test_meets():
    assert meets({"on": True, "brightness": 20, "color": "#FFFFFF"}, DIM)
    assert meets({"on": False, "brightness": 20}, {"on": False, "brightness": 90})
    assert not meets({"on": False, "brightness": 20}, DIM)
    assert not meets(None, 0)
    assert meets(22, 22.0)


# ---------------------------------------------------------------------------- przez szynę w pamięci

class FakeCoordinator(Agent):
    """Przyjmuje wszystko oprócz światła w salonie (udaje trwającą scenę filmową)."""
    role = "coordinator"

    def on_message(self, msg):
        if msg["content"]["type"] == "proposal":
            refuse = msg["content"]["actuator_id"] == "light_salon"
            self.reply(msg, "reject" if refuse else "accept",
                       {**msg["content"], "type": "decision", "conflict": None}, "film" if refuse else "zgoda")


class Inbox:
    def __init__(self):
        self.actions, self.talk = [], []

    def add(self, topic, raw):
        (self.actions if topic.endswith("/set") else self.talk).append((topic, json.loads(raw)))


def run_bus(kills=None, ticks=30):
    inbox = Inbox()
    bus = LocalBus([FakeCoordinator("coordinator", CFG)] + [cls(CFG) for cls in AGENTS.values()], inbox, kills)
    bus.publish(m.T_CONTROL, {"event": "start", "run_id": "bus"})
    for tick in range(ticks):
        bus.publish(m.T_CLOCK, {"tick": tick, "sim_time": f"2027-01-11T19:{tick:02}:00"})
        for room in ROOMS:
            state = {"type": "room_state", "room": room, **room_state(lux=10.0)}
            bus.publish(m.T_ALL_MSG, m.build("inform", f"room_agent_{room}", "all", state, tick, "x", "r"))
        for kind in DEVICES:
            for room in DEVICES[kind]:
                value = {"light": 0, "blinds": 0, "thermostat": 22.5, "audio": 0}[kind]
                bus.publish(m.sensor_topic(f"{CONFIRM_SENSOR[kind]}_{room}"), {"tick": tick, "value": value})
    return inbox


def test_bus_with_coordinator():
    inbox = run_bus()
    assert {topic.split("/")[2] for topic, _ in inbox.actions} == \
        {f"light_{r}" for r in ROOMS if r not in ("salon", "korytarz")}
    assert all(x["agent_id"] == "light_agent" and x["reason"] for _, x in inbox.actions)


def test_bus_when_coordinator_dies():
    inbox = run_bus(kills={"coordinator": 3})
    assert "light_salon" in {topic.split("/")[2] for topic, _ in inbox.actions}  # nie ma komu odmówić
    assert all("(bez koordynatora)" in x["reason"] for _, x in inbox.actions)


def test_bus_is_repeatable():
    assert run_bus().talk == run_bus().talk
