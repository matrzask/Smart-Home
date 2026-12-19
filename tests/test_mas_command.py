"""CommandAgent: słownik poleceń i rozmowa o komendzie. Polecenia wymyślone do testów kodu,
bez związku z zestawem komend z ewaluacji."""
import json
import sys

import pytest

from helpers import ROOT

sys.path.insert(0, str(ROOT / "agents"))
from mas import messages as m  # noqa: E402
from mas.command_agent import CommandAgent  # noqa: E402
from mas.house import ROOMS  # noqa: E402
from mas.policies import command_rules, make_policy  # noqa: E402
from mas.policies.coordinator_rules import load_file, valid_intent  # noqa: E402

CFG = json.loads((ROOT / "config/agents.json").read_text(encoding="utf-8"))
KEEP_TTL = load_file(CFG, "commands_file")["keep_ttl_ticks"]
OFF = {"on": False}


def understand(text, room="salon"):
    result = make_policy("command_agent", CFG).decide({"text": text, "room": room, "tick": 10, "rooms": {}})
    assert isinstance(result["reason"], str) and result["reason"]
    assert all(valid_intent(i, load_file(CFG, "scenes_file")) for i in result["intents"])
    return result["intents"]


def put(device, value, *rooms, **extra):
    return {"intent": "set", "device": device, "rooms": list(rooms) or ["salon"], "value": value, **extra}


def change(device, delta, *rooms, **extra):
    return {"intent": "adjust", "device": device, "rooms": list(rooms) or ["salon"], "delta": delta, **extra}


# ---------------------------------------------------------------------------- słownik

def test_normalize_removes_polish_letters_and_punctuation():
    assert command_rules.normalize("Zgaś ŚWIATŁO, żółw 21,5°C!") == "zgas swiatlo , zolw 21.5 stopni c ,"


@pytest.mark.parametrize("text, expected", [
    ("Zgaś światło", put("light", OFF)),
    ("Proszę zgasić lampę w kuchni", put("light", OFF, "kuchnia")),
    ("ZAPAL ŚWIATŁO W ŁAZIENCE!!!", put("light", {"on": True, "brightness": 80}, "lazienka")),
    ("Ustaw światło na 40%", put("light", {"on": True, "brightness": 40})),
    ("Światło na 0%", put("light", OFF)),
    ("Jaśniej", change("light", 20)),
    ("Przyciemnij trochę światło", change("light", -10)),
    ("Przyciemnij światło o trzydzieści procent", change("light", -30)),
    ("Opuść rolety w sypialni", put("blinds", 0, "sypialnia")),
    ("Odsłoń okna", put("blinds", 100)),
    ("Odsłoń zasłony", put("blinds", 100)),
    ("Rolety do połowy", put("blinds", 50)),
    ("Podnieś rolety o 20 procent", change("blinds", 20)),
    ("Cieplej", change("thermostat", 1)),
    ("Zrób chłodniej o 2 stopnie", change("thermostat", -2)),
    ("Ustaw 21,5°C w pokoju dziecka", put("thermostat", 21.5, "pokoj_dziecka")),
    ("Dwadzieścia dwa stopnie w kuchni", put("thermostat", 22, "kuchnia")),
    ("Włącz muzykę", put("audio", {"on": True, "scene": "music"})),
    ("Włącz wiadomości w kuchni", put("audio", {"on": True, "scene": "news"}, "kuchnia")),
    ("Wyłącz muzykę", put("audio", OFF)),
    ("Głośniej", change("audio", 15)),
    ("Zrób dużo ciszej", change("audio", -30)),
])
def test_single_device_commands(text, expected):
    assert understand(text) == [expected]


@pytest.mark.parametrize("text, scene, room", [
    ("Przygotuj dom na wieczór filmowy", "MOVIE", "salon"),
    ("Włącz tryb filmowy w pokoju dziecka", "MOVIE", "pokoj_dziecka"),
    ("Dobranoc", "NIGHT", "salon"),
    ("Dzień dobry", "MORNING", "salon"),
    ("Wychodzimy", "AWAY", None),
    ("Tryb nocny w całym domu", "NIGHT", None),
])
def test_scenes(text, scene, room):
    assert understand(text) == [{"intent": "scene", "scene": scene, "room": room}]


@pytest.mark.parametrize("text", ["Koniec filmu", "Wyłącz tryb filmowy", "Wróć do trybu automatycznego"])
def test_release(text):
    assert understand(text) == [{"intent": "release", "rooms": ["salon"]}]


def test_several_orders_in_one_sentence():
    assert understand("Zgaś światło i opuść rolety w sypialni, a w kuchni włącz radio") == [
        put("light", OFF), put("blinds", 0, "sypialnia"), put("audio", {"on": True, "scene": "music"}, "kuchnia")]


def test_parts_without_verb_join_previous_order():
    assert understand("Zgaś światło w salonie i w kuchni") == [put("light", OFF, "salon", "kuchnia")]
    assert understand("Zgaś światło i muzykę") == [put("light", OFF), put("audio", OFF)]
    assert understand("Ustaw światło i rolety na 50%") == [
        put("light", {"on": True, "brightness": 50}), put("blinds", 50)]


def test_whole_house_and_named_room():
    assert understand("Zgaś światło w całym domu") == [put("light", OFF, *ROOMS)]
    assert understand("Wyłącz wszystko w kuchni") == [put("light", OFF, "kuchnia"), put("audio", OFF, "kuchnia")]


@pytest.mark.parametrize("text", ["Zostaw światło", "Nie gaś światła", "Zostaw proszę zapaloną lampę"])
def test_keep_light_leaves_brightness_and_lasts_until_morning(text):
    assert understand(text, "pokoj_dziecka") == [put("light", {"on": True}, "pokoj_dziecka", ttl_ticks=KEEP_TTL)]


def test_negation_never_does_the_opposite():
    assert understand("Nie podnoś rolet") == [change("blinds", 0, ttl_ticks=KEEP_TTL)]
    assert understand("Nie włączaj światła") == [put("light", OFF, ttl_ticks=KEEP_TTL)]
    assert understand("Nie chcę muzyki") == []


@pytest.mark.parametrize("text", [
    "Opowiedz mi dowcip", "Jaka jest temperatura w salonie?", "Otwórz okno", "Ale tu ponuro", "...",
    "Zgaś światło za 10 minut", "Włącz muzykę, gdy wrócę", "Włącz telewizor", "Włącz światło o 20"])
def test_not_understood_instead_of_guessing(text):
    assert understand(text) == []


# ---------------------------------------------------------------------------- agent

def command(text="Zgaś światło", room="salon", tick=7):
    return {"tick": tick, "room": room, "text": text, "source": "live"}


def clock(agent, tick):
    return agent.handle(m.T_CLOCK, {"tick": tick, "sim_time": "2027-01-11T17:10:00"})


def make_agent():
    agent = CommandAgent(CFG)
    agent.handle(m.T_CONTROL, {"event": "start", "run_id": "test"})
    clock(agent, 7)
    return agent


def test_command_becomes_intent_request_in_the_same_tick():
    [(topic, msg, qos)] = make_agent().handle(m.T_COMMAND, command())
    assert topic == "or/agents/coordinator/msg" and qos == 1
    assert m.check(msg) is None and msg["performative"] == "request" and msg["tick"] == 7
    assert msg["content"] == {"type": "intent", "intents": [put("light", OFF)], "room": "salon",
                              "text": "Zgaś światło"}


def test_unknown_command_is_announced():
    [(topic, msg, _)] = make_agent().handle(m.T_COMMAND, command("Opowiedz mi dowcip"))
    assert topic == m.T_ALL_MSG and msg["performative"] == "inform"
    assert msg["content"] == {"type": "not_understood", "room": "salon", "text": "Opowiedz mi dowcip"}


@pytest.mark.parametrize("bad", [{"text": ""}, {"text": 5}, {"room": "piwnica"}, {"room": None}, {"tick": "7"},
                                 {"tick": True}])
def test_badly_formatted_command_is_skipped(bad):
    assert make_agent().handle(m.T_COMMAND, {**command(), **bad}) == []


def test_same_command_delivered_twice_runs_once():
    agent = make_agent()
    assert len(agent.handle(m.T_COMMAND, command())) == 1
    assert agent.handle(m.T_COMMAND, command()) == []
    assert len(agent.handle(m.T_COMMAND, command(tick=8))) == 1  # powtórzona później to nowa komenda


def test_dead_coordinator_means_direct_settings():
    agent = make_agent()
    agent.handle(m.status_topic("coordinator"), {"status": "offline"})
    out = agent.handle(m.T_COMMAND, command("Wieczór filmowy"))
    assert [t for t, _, _ in out] == [m.msg_topic(a) for a in ("light_agent", "blinds_agent", "audio_agent")]
    assert len({msg["conversation_id"] for _, msg, _ in out}) == 1
    for _, msg, _ in out:
        assert msg["performative"] == "request" and "(bez koordynatora)" in msg["reason"]
        assert msg["content"]["type"] == "settings" and msg["content"]["scene"] == "MOVIE"
        [action] = msg["content"]["actions"]
        assert set(action) == {"actuator_id", "value", "priority", "ttl_ticks", "reason"}
        assert action["priority"] == "command" and "(bez koordynatora)" in action["reason"]


def test_release_without_coordinator_is_announced():
    agent = make_agent()
    agent.handle(m.status_topic("coordinator"), {"status": "offline"})
    [(topic, msg, _)] = agent.handle(m.T_COMMAND, command("Koniec filmu"))
    assert topic == m.T_ALL_MSG and msg["content"] == {"type": "scene", "room": "salon", "scene": None}


def test_coordinator_dying_during_conversation():
    agent = make_agent()
    [(_, request, _)] = agent.handle(m.T_COMMAND, command())
    [(topic, msg, _)] = agent.handle(m.status_topic("coordinator"), {"status": "offline"})
    assert topic == m.msg_topic("light_agent") and msg["conversation_id"] == request["conversation_id"]
    assert all(clock(agent, t) == [] for t in range(8, 20))  # tylko raz


def test_silent_coordinator_times_out():
    agent = make_agent()
    agent.handle(m.T_COMMAND, command())
    sent = {t: clock(agent, t) for t in range(8, 20)}
    [tick] = [t for t, out in sent.items() if out]
    assert tick == 7 + 2 * CFG["mas"]["reply_timeout_ticks"] + 1
    assert sent[tick][0][0] == m.msg_topic("light_agent")


def test_command_result_closes_conversation():
    agent = make_agent()
    [(_, request, _)] = agent.handle(m.T_COMMAND, command())
    answer = m.build("inform", "coordinator", "command_agent",
                     {"type": "command_result", "status": "done", "accepted": ["light_salon"], "rejected": []},
                     7, "komenda wykonana", request["conversation_id"])
    agent.handle(m.msg_topic("command_agent"), answer)
    assert all(clock(agent, t) == [] for t in range(8, 20))


def test_relative_command_without_coordinator_uses_confirmation_sensor():
    agent = make_agent()
    agent.handle(m.sensor_topic("light_level_salon"), {"tick": 7, "value": 60})
    agent.handle(m.status_topic("coordinator"), {"status": "offline"})
    [(_, msg, _)] = agent.handle(m.T_COMMAND, command("Jaśniej"))
    assert msg["content"]["actions"][0]["value"] == {"on": True, "brightness": 80}
