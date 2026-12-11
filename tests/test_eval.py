"""Testy ewaluatora (eval/summarize.py): metryki na małych logach i na pełnym przebiegu offline."""
import gzip
import json
import sys

import sim
from helpers import ROOT

sys.path.insert(0, str(ROOT / "eval"))
import summarize  # noqa: E402


def room(temp=21.0, occupants=(), lamp_on=True, brightness=80, blinds=100, setpoint=21.0, audio=True):
    return {"temp_c": temp, "lamp": {"on": lamp_on, "brightness": brightness, "color": "#FFFFFF"},
            "blinds_pos": blinds, "setpoint_c": setpoint, "occupants": list(occupants),
            "audio": {"on": False, "volume": 0, "scene": "off"} if audio else None}


def state(tick, rooms, residents, energy=1.0, cost=1.0):
    return {"type": "state", "tick": tick,
            "state": {"rooms": rooms, "residents": residents, "energy_total_kwh": energy, "cost_total_pln": cost}}


def person(location, pref=21.0, activity="home"):
    return {"location": location, "pref_now_c": pref, "activity": activity}


def action(tick, actuator, value, accepted=True, reason="ok", effective=True, latency=1):
    return {"type": "action", "tick": tick, "actuator": actuator, "agent_id": "a",
            "payload": {"value": value, "agent_id": "a", "tick": tick - latency, "reason": "test"},
            "accepted": accepted, "reason": reason, "latency_ticks": latency, "effective": effective and accepted}


START = {"type": "run_start", "run_id": "t", "seed": 1, "scenario": "test",
         "config": {"sim": {"minutes_per_tick": 1, "tick_real_seconds": 2.0},
                    "house": {"rooms": {"salon": {"thermostat": True}, "korytarz": {"thermostat": False}}}}}


def test_matches_ranges_dicts_and_values():
    assert summarize.matches(5, [0, 10])
    assert not summarize.matches(11, [0, 10])
    assert not summarize.matches(True, [0, 10])
    assert summarize.matches({"on": True, "scene": "movie", "volume": 30}, {"on": True, "scene": "movie"})
    assert not summarize.matches({"on": False}, {"on": True, "scene": "movie"})
    assert summarize.matches(21.0, 21)


def test_command_accuracy_and_reaction():
    expected = {"deadline_ticks": 3, "light_salon": {"brightness": [0, 30]}, "blinds_salon": [0, 10]}
    events = [START,
              state(0, {"salon": room()}, {}),
              {"type": "user_command", "tick": 0, "room": "salon", "text": "film", "expected": expected,
               "accepted": True},
              action(1, "light_salon", {"brightness": 20}),
              action(1, "blinds_salon", 0),
              state(1, {"salon": room(brightness=20, blinds=50)}, {}),
              state(2, {"salon": room(brightness=20, blinds=0)}, {})]
    m = summarize.metrics(events)
    assert m["commands"] == 1
    assert m["command_accuracy_pct"] == 100.0
    assert m["details"]["commands"][0]["ok_tick"] == 2
    assert m["reaction_ticks"] == 1 and m["reaction_s"] == 2.0


def test_command_missed_when_state_late_or_wrong():
    expected = {"deadline_ticks": 1, "blinds_salon": [0, 10]}
    events = [START, state(0, {"salon": room()}, {}),
              {"type": "user_command", "tick": 0, "room": "salon", "text": "x", "expected": expected},
              action(1, "blinds_salon", 0),
              state(1, {"salon": room(blinds=50)}, {}),   # rolety jeszcze jadą, a termin minął
              state(2, {"salon": room(blinds=0)}, {})]
    m = summarize.metrics(events)
    assert m["command_accuracy_pct"] == 0.0
    assert m["reaction_ticks"] == 1  # akcja była dobra, tylko efekt przyszedł za późno


def test_switched_off_lamp_counts_as_zero_brightness():
    expected = {"light_salon": {"brightness": [0, 30]}}
    events = [START, state(0, {"salon": room()}, {}),
              {"type": "user_command", "tick": 0, "room": "salon", "text": "x", "expected": expected},
              state(1, {"salon": room(lamp_on=False, brightness=80)}, {})]
    assert summarize.metrics(events)["command_accuracy_pct"] == 100.0


def test_discomfort_counts_person_minutes_in_thermostat_rooms():
    events = [START,
              state(0, {"salon": room(temp=20.5), "korytarz": room(temp=15.0)},
                    {"p1": person("salon", 21.0), "p2": person("salon", 23.0), "p3": person("korytarz", 21.0),
                     "p4": person("outside", 21.0)}),
              state(1, {"salon": room(temp=21.5), "korytarz": room(temp=15.0)},
                    {"p1": person("salon", 21.0), "p2": person("salon", 23.0)})]
    m = summarize.metrics(events)
    # krok 0: p2 odbiega o 2,5 °C; krok 1: p2 o 1,5 °C. Korytarz i osoby poza domem się nie liczą.
    assert m["discomfort_min"] == 2
    assert m["discomfort_pct"] == 50.0


def test_rejected_ineffective_and_latency():
    events = [START, state(0, {"salon": room()}, {}),
              action(1, "thermostat_korytarz", 21, accepted=False, reason="no_such_device"),
              action(1, "blinds_salon", 120, accepted=False, reason="out_of_range"),
              action(1, "blinds_salon", 0, effective=False, latency=3),
              action(1, "thermostat_salon", 22),
              state(1, {"salon": room()}, {})]
    m = summarize.metrics(events)
    assert m["actions"] == 4 and m["rejected"] == 2 and m["rejected_pct"] == 50.0
    assert m["rejected_by_reason"] == {"no_such_device": 1, "out_of_range": 1}
    assert m["ineffective_actions"] == 1
    assert m["latency_ticks_mean"] == 1.5


def test_unwanted_actions():
    residents = {"p1": person("salon", 22.0), "p2": person("sypialnia", 21.0, "sleep")}
    rooms = {"salon": room(occupants=["p1"]), "sypialnia": room(occupants=["p2"]), "kuchnia": room()}
    events = [START, state(0, rooms, residents),
              action(1, "light_salon", {"on": False}),             # ktoś nie śpi w salonie: niepożądane
              action(1, "light_sypialnia", {"on": False}),         # śpi: w porządku
              action(1, "light_kuchnia", {"on": False}),           # pusto: w porządku
              action(1, "thermostat_salon", 19),                  # 19 < 22 − 1: niepożądane
              action(1, "thermostat_salon", 21.5),                # w tolerancji
              state(1, rooms, residents)]
    m = summarize.metrics(events)
    assert [u["why"] for u in m["details"]["unwanted"]] == ["light_off_occupied", "setpoint_below_pref"]

    # to samo zaraz po komendzie w tym pokoju jest decyzją użytkownika
    events.insert(2, {"type": "user_command", "tick": 0, "room": "salon", "text": "zgaś"})
    assert summarize.metrics(events)["unwanted_actions"] == 0


class ScriptedInbox(sim.Inbox):
    """Prosty „agent” w trybie offline: wysyła zaplanowane akcje w zadanym kroku."""

    def __init__(self, plan):
        super().__init__()
        self.plan, self.tick = plan, 0

    def take(self, name):
        if name == "actions":
            for actuator, value in self.plan.get(self.tick, []):
                msg = {"value": value, "agent_id": "test", "tick": self.tick - 1, "reason": "test"}
                self.add(f"or/actuators/{actuator}/set", json.dumps(msg).encode())
            self.tick += 1
        return super().take(name)


def test_full_offline_run_with_scripted_agent(tmp_path):
    # wieczór filmowy: komenda o 20:00 (krok 180) z terminem 5 kroków
    plan = {181: [("light_salon", {"brightness": 20}), ("blinds_salon", 0), ("audio_salon", {"on": True, "scene": "movie"}),
                  ("thermostat_korytarz", 21)]}
    sim.run(sim.parse_args(["--offline", "--seed", "1", "--run-id", "a", "--runs-dir", str(tmp_path)]),
            ScriptedInbox(plan))
    sim.main(["--offline", "--seed", "1", "--run-id", "base", "--runs-dir", str(tmp_path)])

    with open(tmp_path / "a" / "events.jsonl", "rb") as src, gzip.open(tmp_path / "a" / "events.jsonl.gz", "wb") as gz:
        gz.write(src.read())
    (tmp_path / "a" / "events.jsonl").unlink()  # ewaluator czyta też spakowany log

    out = tmp_path / "out"
    rows = summarize.main([str(tmp_path / "a"), "--baseline", str(tmp_path / "base"),
                           "--out", str(out), "--save-logs"])
    m = rows[0]
    assert m["command_accuracy_pct"] == 100.0 and m["reaction_ticks"] == 1
    assert m["actions"] == 4 and m["rejected"] == 1
    assert m["rejected_by_reason"] == {"no_such_device": 1}
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["vs_baseline"][0]["baseline"] == "base"
    assert (out / "runs.csv").exists() and (out / "summary.md").exists()
    assert (out / "runs" / "a" / "events.jsonl.gz").exists() and (out / "runs" / "a" / "config.json").exists()
