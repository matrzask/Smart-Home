"""Percepcja: temperatura, obecność, tryby pokoju i RoomAgent karmiony wiadomościami przez handle()."""
import copy
import json
import random
import statistics
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))

from mas import messages as m  # noqa: E402
from mas.beliefs import NoisyBelief, OccupancyBelief, SensorBelief, TempBelief, room_mode  # noqa: E402
from mas.room_agent import RoomAgent  # noqa: E402

CFG = json.loads((ROOT / "config/agents.json").read_text(encoding="utf-8"))
P = CFG["mas"]["beliefs"]


# ---------------------------------------------------------------------------- temperatura

def filled(readings, delay=0):
    """readings: {krok pomiaru: wartość}"""
    belief = TempBelief(P)
    for tick, value in readings.items():
        belief.add(value, tick, tick + delay)
    return belief


def test_temp_ignores_extremes_and_noise():
    assert filled({t: x for t, x in enumerate([21, 21.2, 20.8, 35, 21.1, 20.9, 21])}).value() == pytest.approx(21.04)
    rng = random.Random(1)
    errors = [filled({t: 21 + rng.gauss(0, 0.3) for t in range(7)}).value() - 21 for _ in range(500)]
    assert statistics.pstdev(errors) < 0.15  # szum czujnika 0,3


def test_temp_before_any_reading():
    belief = TempBelief(P)
    assert (belief.value(), belief.age(0), belief.status(0)) == (None, None, "stale")
    assert belief.status(P["offline_ticks"] + 1) == "offline"


def test_late_reading_does_not_replace_newer():
    belief = filled({5: 21.0, 6: 22.0})
    assert not belief.add(10.0, 4, 7)
    assert belief.value() == 21.5 and belief.age(7) == 1
    assert not belief.add(22.0, 6, 7)  # powtórzona wiadomość to nie drugi identyczny pomiar
    assert belief.repeats == 1


def test_temp_status_ok_stale_offline():
    belief = filled({t: 21 + t / 100 for t in range(10)})
    assert belief.status(10) == "ok"
    assert belief.status(9 + P["stale_ticks"]) == "ok"
    assert belief.status(10 + P["stale_ticks"]) == "stale"
    assert belief.status(10 + P["offline_ticks"]) == "offline"


def test_constant_delay_is_not_a_fault():
    belief = filled({t: 21 + t / 100 for t in range(30)}, delay=3)
    assert belief.delay() == 3 and belief.age(33) == 4
    assert belief.status(32 + P["stale_ticks"]) == "ok"  # opóźnienie nie zjada zapasu
    assert belief.status(33 + P["offline_ticks"]) == "offline"


def test_frozen_sensor_and_recovery():
    belief = filled({0: 20.0, 1: 20.1})
    for t in range(2, 2 + P["freeze_repeats"]):
        assert belief.status(t) == "ok"
        belief.add(20.2, t, t)
    assert belief.status(t) == "frozen"
    belief.add(23.0, t + 1, t + 1)
    assert belief.status(t + 1) == "ok"
    assert belief.value() == 23.0  # zamrożone odczyty już się nie liczą


def test_old_readings_forgotten_after_silence():
    belief = filled({0: 20.0, 1: 20.1, 60: 23.0})
    assert belief.value() == 23.0


def test_darkness_is_not_a_frozen_light_sensor():
    lux = NoisyBelief(P)
    for t in range(20):
        lux.add(0.0, t, t)
    assert lux.status(20) == "ok"
    for t in range(20, 30):
        lux.add(150.2, t, t)
    assert lux.status(30) == "frozen"


# ---------------------------------------------------------------------------- filtr obecności

def occupancy(motion, hall, rate=P["motion_if_occupied"]):
    """motion, hall: listy odczytów od kroku 0 (None = zginął). Zwraca (p, filtr)."""
    belief = OccupancyBelief(P)
    for tick, (a, b) in enumerate(zip(motion, hall)):
        if a is not None:
            belief.motion[tick] = a
        if b is not None:
            belief.hall[tick] = b
        p = belief.update(tick, rate)
        belief.decide(p, known=True)
    return p, belief


def test_filter_moves_in_the_right_direction():
    assert occupancy([1], [0])[0] > P["occupied_above"]
    assert occupancy([0] * 10, [0] * 10)[0] < P["empty_below"]
    quiet_hall, busy_hall = occupancy([1] + [None] * 5, [0] * 6)[0], occupancy([1] + [None] * 5, [1] * 6)[0]
    assert quiet_hall > busy_hall > 0.5  # bez ruchu w korytarzu nikt nie wyszedł


def test_two_thresholds_keep_previous_mode():
    belief = OccupancyBelief(P)
    assert belief.mode == "UNKNOWN"
    assert belief.decide(0.5, True) == "UNKNOWN"
    assert belief.decide(0.9, True) == "OCCUPIED"
    assert belief.decide(0.4, True) == "OCCUPIED"
    assert belief.decide(0.1, True) == "EMPTY"
    assert belief.decide(0.4, True) == "EMPTY"
    assert belief.decide(0.1, False) == "UNKNOWN"


def test_late_readings_give_the_same_result():
    rng = random.Random(3)
    motion, hall = [int(rng.random() < 0.2) for _ in range(40)], [int(rng.random() < 0.1) for _ in range(40)]
    on_time, late = occupancy(motion, hall)[0], OccupancyBelief(P)
    for now in range(40 + 4):
        if 0 <= now - 4 < 40:
            late.motion[now - 4], late.hall[now - 4] = motion[now - 4], hall[now - 4]
        p = late.update(min(now, 39), P["motion_if_occupied"])  # bez świeżych odczytów: sama predykcja
    assert p == pytest.approx(on_time)


def test_filter_memory_is_bounded():
    _, belief = occupancy([0] * 500, [0] * 500)
    assert max(len(belief.motion), len(belief.hall), len(belief.rate)) <= P["stale_ticks"] + 2


def test_room_mode():
    night = {"from": "22:30", "to": "06:45"}
    assert room_mode("OCCUPIED", 23 * 60, None, night) == "NIGHT"
    assert room_mode("OCCUPIED", 12 * 60, None, night) == "OCCUPIED"
    assert room_mode("OCCUPIED", 23 * 60, None, None) == "OCCUPIED"
    assert room_mode("OCCUPIED", 23 * 60, "MOVIE", night) == "MOVIE"
    assert room_mode("OCCUPIED", 12 * 60, "AWAY", night) == "OCCUPIED"
    assert room_mode("EMPTY", 23 * 60, "MOVIE", night) == "EMPTY"
    assert room_mode("UNKNOWN", 23 * 60, "MOVIE", night) == "UNKNOWN"


# ---------------------------------------------------------------------------- RoomAgent

class Room:
    """Prowadzi jednego RoomAgenta krok po kroku: zegar, potem odczyty z tego kroku."""

    def __init__(self, room="salon", start="17:00", delay=0):
        self.agent, self.room, self.delay = RoomAgent(room, copy.deepcopy(CFG)), room, delay
        self.minute = int(start[:2]) * 60 + int(start[3:])
        self.tick, self.queue, self.sent = 0, [], []
        self.agent.handle(m.T_CONTROL, {"event": "start", "run_id": "t"})
        self.agent.handle(m.status_topic("coordinator"), {"status": "online"})

    def step(self, motion=0, hall=0, temp=None, **other):
        """None w motion/hall = odczyt zginął. Zwraca room_state wysłane w tym kroku."""
        minute = (self.minute + self.tick) % 1440
        out = self.agent.handle(m.T_CLOCK, {"tick": self.tick,
                                            "sim_time": f"2027-01-11T{minute // 60:02}:{minute % 60:02}:00"})
        self.sent = [payload for _, payload, _ in out]
        readings = {f"motion_{m_room}": x for m_room, x in (("korytarz", hall), (self.room, motion))}
        readings[f"temp_{self.room}"] = temp if temp is not None else 21 + (self.tick % 7) / 50
        readings.update({f"{kind}_{self.room}": x for kind, x in other.items()})
        self.queue.append((self.tick + self.delay, self.tick, readings))
        for _, measured, values in [q for q in self.queue if q[0] == self.tick]:
            for sensor_id, x in values.items():
                if x is not None and x != "lost":
                    assert self.agent.handle(m.sensor_topic(sensor_id), {"tick": measured, "value": x}) == []
        self.queue = [q for q in self.queue if q[0] > self.tick]
        self.tick += 1
        return self.agent.state

    def steps(self, n, **kwargs):
        return [self.step(**kwargs) for _ in range(n)]


def test_room_starts_unknown_then_decides():
    r = Room()
    assert r.step()["mode"] == "UNKNOWN"
    assert r.agent.state["p_occupied"] == 0.5
    assert r.steps(20)[-1]["mode"] == "EMPTY"
    r = Room()
    r.step(motion=1)
    assert r.step()["mode"] == "OCCUPIED"


def test_sleeping_child_stays_in_room():
    r = Room("pokoj_dziecka", start="20:28")
    r.step(motion=1, hall=1)  # weszło do pokoju i zasnęło
    r.steps(2)
    states = r.steps(90)
    assert {s["mode"] for s in states} == {"NIGHT"}
    assert states[-1]["p_occupied"] > P["empty_below"]


def test_sleeping_child_survives_parents_in_the_hall():
    r = Room("pokoj_dziecka", start="20:28")
    r.step(motion=1, hall=1)
    r.steps(2)
    for _ in range(8):
        r.step(hall=1)
        assert {s["mode"] for s in r.steps(14)} == {"NIGHT"}


def test_child_entering_at_night_is_noticed():
    r = Room("pokoj_dziecka", start="21:00")
    r.agent.occupancy.mode, r.agent.occupancy.base = "EMPTY", 0.02
    r.steps(5)
    r.step(motion=1, hall=1)
    assert {s["mode"] for s in r.steps(60)} == {"NIGHT"}


def test_awake_person_who_left_is_noticed():
    r = Room()
    r.steps(10, motion=1)
    r.step(hall=1)
    states = r.steps(30)
    assert states[-1]["mode"] == "EMPTY"
    assert states[-1]["empty_ticks"] > 5
    assert states[-1]["empty_ticks"] == states[-2]["empty_ticks"] + 1


def test_single_false_alarm_does_not_change_mode():
    r = Room()
    r.steps(40)
    empty_before = r.agent.state["empty_ticks"]
    r.step(motion=1)
    states = r.steps(10)
    assert {s["mode"] for s in states} == {"EMPTY"}
    assert states[-1]["empty_ticks"] == empty_before + 11  # alarm nie kasuje licznika


def test_movie_scene():
    r = Room()
    r.step(motion=1, hall=1)
    r.step()

    def scene(name, room="salon"):
        r.agent.handle(m.T_ALL_MSG, m.build("inform", "coordinator", "all",
                                            {"type": "scene", "room": room, "scene": name}, r.tick, "x", "c"))
    scene("MOVIE", "kuchnia")
    assert r.step()["mode"] == "OCCUPIED"
    scene("MOVIE")
    assert {s["mode"] for s in r.steps(25)} == {"MOVIE"}  # bez filmu tyle ciszy znaczyłoby pusty pokój
    scene(None, None)  # koniec sceny w całym domu
    assert r.step()["mode"] == "OCCUPIED"


def test_movie_forgotten_when_coordinator_is_dead():
    r = Room()
    r.step(motion=1)
    r.agent.scene = "MOVIE"
    r.step()
    r.agent.handle(m.status_topic("coordinator"), {"status": "offline"})
    r.step(hall=1)  # widzowie wyszli
    r.steps(60)
    assert r.agent.state["mode"] == "EMPTY" and r.agent.scene is None


def test_constant_delay_of_three_steps():
    r, on_time = Room(delay=3), Room()
    rng = random.Random(5)
    plan = [{"motion": int(rng.random() < 0.28), "hall": int(i == 0)} for i in range(60)]
    late = [r.step(**x) for x in plan]
    now = [on_time.step(**x) for x in plan]
    assert {s["motion_status"] for s in late[10:]} == {"ok"}
    assert {s["temp_status"] for s in late[10:]} == {"ok"}
    assert [s["p_occupied"] for s in late[10:]] == [s["p_occupied"] for s in now[7:-3]]  # to samo, 3 kroki później
    assert late[-1]["temp_age"] == 4


def test_delay_switched_on_during_run():
    r = Room()
    r.steps(5, motion=1)
    r.delay = 3
    states = r.steps(12, motion=1)
    assert {s["mode"] for s in states} == {"OCCUPIED"}
    assert {s["motion_status"] for s in states} == {"ok"}


def test_silent_motion_sensor_means_unknown():
    r = Room()
    r.steps(5, motion=1)
    states = r.steps(P["offline_ticks"] + 3, motion="lost")
    assert states[P["stale_ticks"]]["mode"] == "OCCUPIED"
    assert (states[-1]["mode"], states[-1]["motion_status"]) == ("UNKNOWN", "offline")
    assert states[-1]["empty_ticks"] == 0
    assert "czujnik ruchu milczy od" in r.agent._explain(states[-1], r.tick - 1)
    r.step(motion=1)
    assert r.step()["mode"] == "OCCUPIED"


def test_silent_hall_sensor_does_not_empty_the_room_from_memory():
    r = Room()
    r.steps(30)
    r.steps(20, hall="lost")
    r.step(motion=1, hall="lost")  # nie wiemy, czy ktoś przeszedł, więc jeden ruch wystarcza
    assert r.step(hall="lost")["mode"] == "OCCUPIED"


def test_frozen_temperature_is_reported_at_once():
    r = Room()
    r.steps(6)
    sent = []
    for _ in range(P["freeze_repeats"] + 1):
        r.step(temp=21.5)
        sent += r.sent
    frozen = [s for s in sent if s["content"]["temp_status"] == "frozen"]
    assert frozen and "czujnik temperatury się zaciął" in frozen[0]["reason"]


def test_hall_is_occupied_only_right_after_motion():
    r = Room("korytarz")
    r.agent.handle(m.sensor_topic("motion_korytarz"), {"tick": 0, "value": 0})
    modes = [r.step(motion=x, hall=x)["mode"] for x in (0, 0, 1, 0, 0, 0)]
    assert modes[1:] == ["EMPTY", "EMPTY", "OCCUPIED", "OCCUPIED", "EMPTY"]


def test_messages_heartbeat_and_changes():
    r = Room()
    r.steps(31)  # po kroku 30 pokój jest już na pewno pusty
    heartbeat = []
    for _ in range(10):
        r.step()
        heartbeat.append([s["content"]["type"] for s in r.sent])
    assert [len(x) for x in heartbeat] == [0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    r.step(window=1)
    r.step()
    assert [s["content"]["window_open"] for s in r.sent] == [True]  # od razu, bez czekania na krok decyzyjny
    r.steps(4)
    for _ in range(7):
        r.step(temp=23)
    assert r.agent.sent["temp_c"] > 22.5


def test_message_format():
    r = Room()
    r.step(motion=1, lux=40.0, door=0, window=0)
    r.step()
    msg = r.sent[0]
    assert m.check(msg) is None
    assert msg["performative"] == "inform" and msg["receiver"] == "all"
    assert set(msg["content"]) == {"type", "room", "mode", "p_occupied", "empty_ticks", "temp_c", "temp_status",
                                   "temp_age", "motion_status", "lux", "lux_status", "window_open", "door_open"}
    assert msg["content"]["window_open"] is False and msg["content"]["lux"] == 40.0
    assert msg["reason"].startswith("ruch 1 min temu, p=0,9")


def test_silent_window_sensor_is_unknown():
    r = Room()
    r.step(window=1)
    assert r.step()["window_open"] is True
    assert r.steps(40)[-1]["window_open"] is None


def test_subscriptions():
    topics = [t for t, _ in RoomAgent("salon", CFG).extra_subscriptions()]
    assert sorted(topics) == sorted(f"or/sensors/{s}" for s in (
        "temp_salon", "motion_salon", "lux_salon", "door_salon", "window_salon", "motion_korytarz"))
    topics = [t for t, _ in RoomAgent("korytarz", CFG).extra_subscriptions()]
    assert len(topics) == len(set(topics))
    with pytest.raises(ValueError):
        RoomAgent("garaz", CFG)


def test_new_run_forgets_everything():
    r = Room()
    r.steps(5, motion=1)
    r.agent.handle(m.T_CONTROL, {"event": "start", "run_id": "drugi"})
    r.tick, r.queue = 0, []
    assert r.step()["mode"] == "UNKNOWN"


def test_silence_counts_from_typical_delay():
    belief = SensorBelief(P)
    for t in range(10):
        belief.add(0, t, t + 2)
    assert belief.silence(12) == 1
