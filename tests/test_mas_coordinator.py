"""Koordynator: rozwijanie komend, konflikty priorytetów, terminy ustaleń i awarie.
Agenci urządzeń to atrapy, które tylko odpowiadają na prośby."""
import json
import sys

import pytest

from helpers import ROOT

sys.path.insert(0, str(ROOT / "agents"))
from mas import messages as m  # noqa: E402
from mas.base import Agent  # noqa: E402
from mas.command_agent import CommandAgent  # noqa: E402
from mas.coordinator import Coordinator  # noqa: E402
from mas.house import DEVICE_AGENT, ROOMS  # noqa: E402
from mas.local_bus import LocalBus  # noqa: E402
from mas.policies.coordinator_rules import expand, load_file  # noqa: E402

CFG = json.loads((ROOT / "config/agents.json").read_text(encoding="utf-8"))
P = CFG["mas"]["coordinator"]
SCENES = load_file(CFG, "scenes_file")
MOVIE_LIGHT = {"on": True, "brightness": 20}


class FakeDevice(Agent):
    """Przyjmuje wszystko (albo odrzuca wskazane, albo milczy) i pamięta, o co go proszono."""
    role = "device_agent"

    def __init__(self, agent_id, refuse=(), silent=False):
        super().__init__(agent_id, CFG)
        self.refuse, self.silent, self.asked = refuse, silent, []

    def on_message(self, msg):
        if msg["content"]["type"] != "settings":
            return
        self.asked += msg["content"]["actions"]
        if self.silent:
            return
        ids = [a["actuator_id"] for a in msg["content"]["actions"]]
        ok = [i for i in ids if i not in self.refuse]
        rejected = [{"actuator_id": i, "reason": "out_of_range:position"} for i in ids if i not in ok]
        self.reply(msg, "accept" if ok else "reject",
                   {"type": "settings_result", "accepted": ok, "rejected": rejected}, "atrapa")


class House:
    """Szyna z CommandAgentem, koordynatorem i atrapami urządzeń. Log to wszystkie rozmowy."""

    def __init__(self, **devices):
        self.log = []
        self.tick = -1
        self.coordinator = Coordinator(CFG)
        self.device = {i: devices.get(i) or FakeDevice(i) for i in DEVICE_AGENT.values()}
        self.bus = LocalBus([CommandAgent(CFG), self.coordinator, *self.device.values()], self)
        self.bus.publish(m.T_CONTROL, {"event": "start", "run_id": "test"})
        self.to(0)

    def add(self, topic, raw):  # skrzynka symulatora
        if topic.endswith("/msg"):
            self.log.append(json.loads(raw))

    def to(self, tick):
        while self.tick < tick:
            self.tick += 1
            self.bus.publish(m.T_CLOCK, {"tick": self.tick, "sim_time": "2027-01-11T20:00:00"})

    def say(self, text, room="salon"):
        self.bus.publish(m.T_COMMAND, {"tick": self.tick, "room": room, "text": text, "source": "live"})

    def send(self, performative, sender, content, receiver="coordinator", cid="c-1"):
        self.bus.publish(m.msg_topic(receiver),
                         m.build(performative, sender, receiver, content, self.tick, "test", cid))

    def propose(self, actuator_id, value, priority, cid="p-1"):
        self.send("propose", DEVICE_AGENT[actuator_id.split("_")[0]],
                  {"type": "proposal", "actuator_id": actuator_id, "value": value, "priority": priority}, cid=cid)

    def room_state(self, room, mode, empty_ticks=0):
        self.send("inform", f"room_agent_{room}",
                  {"type": "room_state", "room": room, "mode": mode, "empty_ticks": empty_ticks}, receiver=m.ALL)

    def fault(self, actuator_id, status):
        self.send("inform", "blinds_agent",
                  {"type": "device_fault", "actuator_id": actuator_id, "status": status, "detail": "test"})

    def of(self, kind):
        return [x for x in self.log if x["content"]["type"] == kind]

    def decision(self, cid="p-1"):
        [msg] = [x for x in self.of("decision") if x["conversation_id"] == cid]
        return msg

    @property
    def claims(self):
        return self.coordinator.claims


# ---------------------------------------------------------------------------- rozwijanie intencji

def values(intents, devices=None):
    return {a["actuator_id"]: a["value"] for a in expand(intents, {"devices": devices or {}}, CFG)}


def scene(name, room="salon"):
    return {"intent": "scene", "scene": name, "room": room}


def test_expand_movie_and_missing_devices():
    assert values([scene("MOVIE")]) == {"light_salon": MOVIE_LIGHT, "blinds_salon": 0,
                                        "audio_salon": {"on": True, "volume": 40, "scene": "movie"}}
    assert set(values([scene("MOVIE", "lazienka")])) == {"light_lazienka"}


def test_expand_away_covers_whole_house():
    out = values([scene("AWAY", "salon")])
    assert {a for a in out if a.startswith("light")} == {f"light_{r}" for r in ROOMS}
    assert out["thermostat_lazienka"] == 17 and "thermostat_korytarz" not in out


def test_expand_stuck_blinds_darkens_light():
    out = values([scene("MOVIE")], {"blinds_salon": {"value": 100, "status": "stuck"}})
    assert out["light_salon"] == {"on": True, "brightness": 10} and "blinds_salon" not in out


@pytest.mark.parametrize("device, delta, current, expected", [
    ("thermostat", 1, 21.5, 22.5), ("thermostat", 3, 25, 26), ("thermostat", 1, None, 22),
    ("blinds", -30, 20, 0),
    ("light", 20, {"on": True, "brightness": 50}, {"on": True, "brightness": 70}),
    ("light", 20, {"on": False}, {"on": True, "brightness": 20}),
    ("light", -20, {"on": False}, {"on": False}),
    ("light", -20, {"on": True, "brightness": 15}, {"on": True, "brightness": 5}),
    ("audio", 15, {"on": True, "volume": 90}, {"on": True, "volume": 100})])
def test_expand_adjust(device, delta, current, expected):
    intent = {"intent": "adjust", "device": device, "rooms": ["salon"], "delta": delta}
    devices = {f"{device}_salon": {"value": current, "status": "ok"}}
    assert values([intent], devices) == {f"{device}_salon": expected}


def test_expand_music_gets_volume_only_when_speaker_is_silent():
    intent = {"intent": "set", "device": "audio", "rooms": ["salon"], "value": {"on": True, "scene": "music"}}
    assert values([intent])["audio_salon"]["volume"] == 40
    playing = {"audio_salon": {"value": {"on": True, "volume": 25}, "status": "ok"}}
    assert "volume" not in values([intent], playing)["audio_salon"]


def test_expand_later_intent_wins():
    keep = {"intent": "set", "device": "light", "rooms": ["salon"], "value": {"on": True}, "ttl_ticks": 600}
    assert values([scene("NIGHT"), keep])["light_salon"] == {"on": True}


# ---------------------------------------------------------------------------- rozmowa o komendzie

def test_movie_conversation_step_by_step():
    house = House()
    house.to(7)  # krok poza kadencją: komenda nie czeka na decyzję
    house.say("Przygotuj dom na wieczór filmowy")
    assert [(x["performative"], x["sender"], x["receiver"], x["content"]["type"]) for x in house.log] == [
        ("request", "command_agent", "coordinator", "intent"),
        ("inform", "coordinator", "all", "scene"),
        ("request", "coordinator", "light_agent", "settings"),
        ("request", "coordinator", "blinds_agent", "settings"),
        ("request", "coordinator", "audio_agent", "settings"),
        ("accept", "light_agent", "coordinator", "settings_result"),
        ("accept", "blinds_agent", "coordinator", "settings_result"),
        ("accept", "audio_agent", "coordinator", "settings_result"),
        ("inform", "coordinator", "command_agent", "command_result")]
    assert len({x["conversation_id"] for x in house.log}) == 1
    assert {x["tick"] for x in house.log} == {7}  # cały łańcuch w jednym kroku
    assert all(m.check(x) is None for x in house.log)
    assert house.device["light_agent"].asked == [
        {"actuator_id": "light_salon", "value": MOVIE_LIGHT, "priority": "command", "ttl_ticks": 150,
         "reason": "scena MOVIE: światło 20%"}]
    assert house.log[-1]["content"] == {"type": "command_result", "status": "done", "rejected": [],
                                        "accepted": ["light_salon", "blinds_salon", "audio_salon"]}


def test_partial_and_failed_result():
    house = House(blinds_agent=FakeDevice("blinds_agent", refuse=("blinds_salon",)))
    house.say("Wieczór filmowy")
    result = house.of("command_result")[-1]["content"]
    assert result["status"] == "partial"
    assert result["rejected"] == [{"actuator_id": "blinds_salon", "reason": "out_of_range:position"}]
    assert "blinds_salon" not in house.claims  # odrzucone ustawienie niczego nie blokuje
    house.say("Opuść rolety")
    assert house.of("command_result")[-1]["content"]["status"] == "failed"


def test_validator_stops_value_out_of_range():
    house = House()
    house.say("Ustaw temperaturę na 35 stopni")
    result = house.of("command_result")[-1]["content"]
    assert result["status"] == "failed"
    assert result["rejected"] == [{"actuator_id": "thermostat_salon", "reason": "out_of_range:setpoint"}]
    assert not house.device["heating_agent"].asked


def test_device_missing_in_room():
    house = House()
    house.say("Opuść rolety", room="lazienka")
    result = house.of("command_result")[-1]["content"]
    assert result["status"] == "failed" and result["rejected"][0]["actuator_id"] == "blinds_lazienka"


def test_silent_device_agent_gives_partial_result_and_command_agent_waits_for_it():
    house = House(blinds_agent=FakeDevice("blinds_agent", silent=True))
    house.say("Wieczór filmowy")
    assert not house.of("command_result")
    house.to(10)
    [msg] = house.of("command_result")
    assert msg["content"]["status"] == "partial" and msg["tick"] == CFG["mas"]["reply_timeout_ticks"] + 1
    assert msg["content"]["rejected"] == [{"actuator_id": "blinds_salon", "reason": "blinds_agent nie odpowiada"}]
    assert len(house.device["light_agent"].asked) == 1  # CommandAgent nie uznał koordynatora za martwego


def test_dead_device_agent_is_not_waited_for():
    house = House()
    house.bus.kill("blinds_agent")
    house.say("Wieczór filmowy")
    [msg] = house.of("command_result")
    assert msg["content"]["rejected"] == [{"actuator_id": "blinds_salon", "reason": "blinds_agent nie działa"}]


def test_device_agent_dying_during_conversation():
    house = House(blinds_agent=FakeDevice("blinds_agent", silent=True))
    house.say("Wieczór filmowy")
    house.bus.kill("blinds_agent")
    assert house.of("command_result")[0]["content"]["status"] == "partial"


def test_dead_coordinator_command_still_reaches_devices():
    house = House()
    house.bus.kill("coordinator")
    house.say("Wieczór filmowy")
    assert [house.device[a].asked[0]["actuator_id"] for a in ("light_agent", "blinds_agent", "audio_agent")] == \
        ["light_salon", "blinds_salon", "audio_salon"]


def test_invalid_intent_is_refused():
    house = House()
    house.send("request", "command_agent",
               {"type": "intent", "intents": [{"intent": "dance"}], "room": "salon", "text": "?"})
    assert house.of("command_result")[0]["content"]["status"] == "failed"


# ---------------------------------------------------------------------------- konflikty

def test_proposal_without_conflict_is_accepted_after_collecting():
    house = House()
    house.to(5)
    house.propose("thermostat_salon", 22.5, "comfort")
    assert not house.of("decision")
    house.to(5 + P["collect_ticks"])
    msg = house.decision()
    assert msg["performative"] == "accept" and msg["receiver"] == "heating_agent"
    assert msg["content"] == {"type": "decision", "actuator_id": "thermostat_salon", "value": 22.5,
                              "priority": "comfort", "conflict": None}
    assert house.claims["thermostat_salon"]["until_tick"] == house.tick + P["claim_ttl_ticks"]["comfort"]


def test_command_beats_comfort():
    house = House()
    house.say("Wieczór filmowy")
    house.propose("light_salon", {"on": True, "brightness": 70}, "comfort")
    house.to(1)
    msg = house.decision()
    assert msg["performative"] == "reject"
    assert msg["reason"] == "komenda (scena MOVIE) jest ważniejsza niż komfort"
    assert msg["content"]["conflict"]["priority"] == "command"
    assert msg["content"]["conflict"]["source"] == "scena MOVIE"


def test_keep_light_beats_energy():
    house = House()
    house.say("Zostaw światło", room="pokoj_dziecka")
    house.to(300)  # po kilku godzinach nadal obowiązuje
    house.propose("light_pokoj_dziecka", {"on": False}, "energy")
    house.to(301)
    assert house.decision()["performative"] == "reject"
    assert house.decision()["content"]["conflict"]["priority"] == "command"


def test_safety_beats_command_and_conflict_is_reported():
    house = House()
    house.say("Ustaw temperaturę na 20 stopni")
    house.propose("thermostat_salon", 18, "safety")
    house.to(1)
    msg = house.decision()
    assert msg["performative"] == "accept" and msg["content"]["conflict"]["priority"] == "command"
    assert house.claims["thermostat_salon"]["priority"] == "safety"


def test_agreeing_proposal_is_accepted_and_command_stays():
    house = House()
    house.say("Opuść rolety")
    house.propose("blinds_salon", 0, "comfort")
    house.to(1)
    assert house.decision()["performative"] == "accept" and house.decision()["content"]["conflict"] is None
    assert house.claims["blinds_salon"]["priority"] == "command"


def test_two_proposals_for_one_device():
    house = House()
    house.propose("light_salon", {"on": False}, "energy", cid="p-1")
    house.propose("light_salon", {"on": True, "brightness": 70}, "comfort", cid="p-2")
    house.propose("light_kuchnia", {"on": True, "brightness": 70}, "comfort", cid="p-3")
    house.propose("light_kuchnia", {"on": True, "brightness": 30}, "comfort", cid="p-4")
    house.to(1)
    assert [house.decision(c)["performative"] for c in ("p-1", "p-2", "p-3", "p-4")] == \
        ["reject", "accept", "accept", "reject"]


def test_bad_proposals_are_rejected():
    house = House()
    house.propose("light_piwnica", {"on": False}, "energy", cid="p-1")
    house.propose("thermostat_salon", 40, "comfort", cid="p-2")
    house.propose("light_salon", {"on": False}, "chaos", cid="p-3")
    house.to(1)
    assert all(house.decision(c)["performative"] == "reject" for c in ("p-1", "p-2", "p-3"))
    assert house.decision("p-2")["reason"] == "out_of_range:setpoint"


def test_policy_cannot_raise_priority_or_invent_actions():
    """Tak może odpowiedzieć LLM w fazie 4: sam podnosi priorytet i dodaje coś od siebie."""
    class Pushy:
        def decide(self, beliefs):
            json.dumps(beliefs)  # przekonania muszą dać się zapisać jako JSON
            return {"actions": [{"actuator_id": "blinds_salon", "value": 100, "priority": "safety", "reason": "x"},
                                {"actuator_id": "audio_salon", "value": {"on": True}, "reason": "x"}, "bzdura"]}
    house = House()
    house.say("Opuść rolety")
    house.coordinator.policy = Pushy()
    house.propose("blinds_salon", 100, "comfort")
    house.to(1)
    assert house.decision()["performative"] == "reject"
    assert house.decision()["reason"] == "priority_conflict:command"
    assert "audio_salon" not in house.claims


def test_minimal_llm_answer_for_command():
    """Format z docs/llm.md: bez priorytetu, terminu i sceny. Resztę dopisuje koordynator."""
    class Llm:
        def decide(self, beliefs):
            return {"actions": [{"actuator_id": "light_salon", "value": MOVIE_LIGHT, "reason": "do filmu"}]}
    house = House()
    house.coordinator.policy = Llm()
    house.say("Wieczór filmowy")
    claim = house.claims["light_salon"]
    assert claim["priority"] == "command" and claim["source"] == "scena MOVIE"
    assert claim["until_tick"] == SCENES["MOVIE"]["ttl_ticks"]


# ---------------------------------------------------------------------------- czas życia ustaleń

def test_claim_expires():
    house = House()
    house.say("Ustaw temperaturę na 24 stopnie")
    ttl = P["claim_ttl_ticks"]["command"]
    house.to(ttl)
    assert "thermostat_salon" in house.claims
    house.to(ttl + 1)
    assert "thermostat_salon" not in house.claims
    house.propose("thermostat_salon", 20.5, "energy")
    house.to(ttl + 2)
    assert house.decision()["performative"] == "accept"


def test_newer_command_replaces_older():
    house = House()
    house.say("Ustaw światło na 30%")
    house.to(3)
    house.say("Jaśniej")
    assert house.claims["light_salon"]["value"] == {"on": True, "brightness": 50}
    assert house.claims["light_salon"]["until_tick"] == 3 + P["claim_ttl_ticks"]["command"]
    house.say("Jaśniej o 10%")  # liczy się od poprzedniego rozkazu, choć czujnik go jeszcze nie pokazał
    assert house.claims["light_salon"]["value"] == {"on": True, "brightness": 60}


def test_relative_command_starts_from_confirmation_sensor():
    house = House()
    house.bus.publish(m.sensor_topic("light_level_salon"), {"tick": 0, "value": 80})  # zapalił domownik
    house.say("Ciemniej")
    assert house.claims["light_salon"]["value"] == {"on": True, "brightness": 60}


def test_movie_ends_after_ttl():
    house = House()
    house.say("Wieczór filmowy")
    house.to(SCENES["MOVIE"]["ttl_ticks"] + 1)
    assert house.of("scene")[-1]["content"] == {"type": "scene", "room": "salon", "scene": None}
    assert not house.claims and not house.coordinator.scenes


def test_release_command_ends_scene():
    house = House()
    house.say("Wieczór filmowy")
    house.to(20)
    house.say("Koniec filmu")
    assert house.of("scene")[-1]["content"]["scene"] is None and not house.claims
    assert house.of("command_result")[-1]["content"]["status"] == "done"
    assert house.of("scene")[-1]["conversation_id"] == house.of("command_result")[-1]["conversation_id"]


def test_scene_ends_in_empty_room_but_single_command_stays():
    house = House()
    house.room_state("salon", "EMPTY", empty_ticks=100)  # w salonie dawno nikogo nie było
    house.say("Wieczór filmowy")
    house.say("Ustaw temperaturę na 23 stopnie")
    for t in range(1, P["release_empty_ticks"] + 1):
        assert house.coordinator.scenes, f"scena skończyła się za wcześnie, krok {t}"
        house.to(t)
        house.room_state("salon", "EMPTY", empty_ticks=100 + t)
    assert not house.coordinator.scenes
    assert set(house.claims) == {"thermostat_salon"}


def test_away_ends_when_someone_comes_back():
    house = House()
    for room in ROOMS:
        house.room_state(room, "OCCUPIED")
    house.say("Wychodzimy")
    assert house.of("scene")[-1]["content"] == {"type": "scene", "room": None, "scene": "AWAY"}
    house.to(3)
    assert house.coordinator.scenes  # jeszcze się ubierają
    for room in ROOMS:
        house.room_state(room, "EMPTY")
    house.to(4)
    house.room_state("korytarz", "OCCUPIED")
    house.to(5)
    assert not house.coordinator.scenes and not house.claims


def test_next_scene_replaces_previous():
    house = House()
    house.say("Wychodzimy")
    house.say("Wieczór filmowy")
    assert house.coordinator.scenes["salon"]["scene"] == "MOVIE"
    assert "thermostat_salon" not in house.claims and "thermostat_kuchnia" in house.claims


# ---------------------------------------------------------------------------- awarie i powroty

def test_blinds_known_as_stuck_before_movie():
    house = House()
    house.fault("blinds_salon", "stuck")
    house.say("Wieczór filmowy")
    assert house.claims["light_salon"]["value"] == {"on": True, "brightness": 10}
    assert not house.device["blinds_agent"].asked
    result = house.of("command_result")[0]["content"]
    assert result["status"] == "partial"
    assert result["rejected"] == [{"actuator_id": "blinds_salon", "reason": "urządzenie jest zablokowane"}]


def test_blinds_jam_during_movie_and_recover():
    house = House()
    house.say("Wieczór filmowy")
    house.to(10)
    house.fault("blinds_salon", "stuck")
    assert house.device["light_agent"].asked[-1]["value"] == {"on": True, "brightness": 10}
    assert house.claims["light_salon"]["until_tick"] == SCENES["MOVIE"]["ttl_ticks"]  # termin sceny bez zmian
    assert len(house.device["audio_agent"].asked) == 1  # reszty sceny nie ruszamy
    assert len(house.of("command_result")) == 1
    house.fault("blinds_salon", "ok")
    assert house.device["light_agent"].asked[-1]["value"] == MOVIE_LIGHT


def test_jammed_blinds_do_not_undo_users_own_setting():
    house = House()
    house.say("Wieczór filmowy")
    house.say("Światło na 35%")
    house.fault("blinds_salon", "stuck")
    assert house.claims["light_salon"]["value"] == {"on": True, "brightness": 35}


def test_manual_change_holds_against_energy():
    house = House()
    house.send("inform", "heating_agent", {"type": "manual_change", "actuator_id": "thermostat_salon", "value": 24,
                                           "ttl_ticks": 120})
    house.propose("thermostat_salon", 20.5, "energy")
    house.to(1)
    assert house.decision()["performative"] == "reject"
    assert "ręczna zmiana domownika" in house.decision()["reason"]


def test_restarted_coordinator_takes_over_claims_and_movie():
    house = House()
    house.to(50)
    house.send("inform", "light_agent", {"type": "claims", "claims": [
        {"actuator_id": "light_salon", "value": MOVIE_LIGHT, "priority": "command", "until_tick": 60,
         "source": "scena MOVIE"},
        {"actuator_id": "light_kuchnia", "value": {"on": True}, "priority": "command", "until_tick": 40,
         "source": "dawno minęło"}]})
    house.room_state("salon", "MOVIE")
    assert set(house.claims) == {"light_salon"}
    assert house.coordinator.scenes["salon"]["until_tick"] == 60
    house.to(61)
    assert house.of("scene")[-1]["content"] == {"type": "scene", "room": "salon", "scene": None}


def test_movie_mode_without_any_claim_is_closed():
    house = House()
    house.room_state("salon", "MOVIE")  # scena sprzed restartu, o której nikt już nic nie wie
    house.to(1)
    assert house.of("scene")[-1]["content"]["scene"] is None


def test_stale_room_state_is_unknown():
    house = House()
    house.room_state("salon", "EMPTY", empty_ticks=5)
    house.to(CFG["mas"]["device"]["room_state_stale_ticks"])
    assert house.coordinator._known_rooms()["salon"]["mode"] == "EMPTY"
    house.to(house.tick + 1)
    assert house.coordinator._known_rooms()["salon"]["mode"] == "UNKNOWN"


def test_new_run_forgets_everything():
    house = House()
    house.say("Wieczór filmowy")
    house.bus.publish(m.T_CONTROL, {"event": "start", "run_id": "drugi"})
    assert not house.claims and not house.coordinator.scenes


def test_incomplete_messages_do_not_crash():
    house = House()
    for kind in ("device_fault", "manual_change", "claims", "intent", "proposal", "room_state",
                 "settings_result", "cokolwiek"):
        house.send("inform", "light_agent", {"type": kind})
    house.to(5)
