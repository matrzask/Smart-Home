"""Testy scenariuszy S1-S4, nowych metryk (eval/summarize.py) i serii eval/run_faza3.py."""
import csv
import json
import sys
import types

import pytest
from helpers import ROOT
from test_eval import START, action, person, room, state, summarize

import config
import run_faza3  # ścieżkę do eval/ dodał już test_eval
import sim
from scenario import event_tick

S1, S2, S3, S4 = run_faza3.SCENARIOS[:4]


def scenario(name):
    return json.loads((ROOT / "scenarios" / f"{name}.json").read_text(encoding="utf-8"))


def commands_of(scen):
    """Komendy scenariusza z numerem kroku, w kolejności wypowiadania."""
    found = [{**e, "tick": event_tick(e["time"], scen["start_time"], 1)}
             for e in scen["events"] if e["type"] == "command"]
    return sorted(found, key=lambda c: c["tick"])


def command(tick, expected, where="salon", text="x"):
    return {"type": "user_command", "tick": tick, "room": where, "text": text, "expected": expected, "accepted": True}


# ---------------------------------------------------------------------------- scenariusze

@pytest.mark.parametrize("name", run_faza3.SCENARIOS)
def test_scenarios_load(name, monkeypatch):
    monkeypatch.chdir(ROOT)
    cfg = config.load("config/sim.json", scenario=f"scenarios/{name}.json")
    assert cfg["scenario"]["name"] == name


def test_s2_has_30_commands_in_three_levels():
    cmds = commands_of(scenario(S2))
    assert len(cmds) == 30
    assert {lv: sum(c["level"] == lv for c in cmds) for lv in summarize.LEVELS} == dict.fromkeys(summarize.LEVELS, 10)
    assert len({c["text"] for c in cmds}) == 30  # poziom odczytujemy po treści
    gaps = [b["tick"] - a["tick"] for a, b in zip(cmds, cmds[1:])]
    assert min(gaps) >= 5  # poprzednia komenda ma czas się wykonać
    texts = {c["text"].lower() for c in cmds}
    assert {"zrób klimat do filmu", "trochę za jasno", "zimno mi tutaj", "wyłącz wszystko oprócz kuchni"} <= texts


@pytest.mark.parametrize("name", [S1, S2, S3, S4])
def test_expected_names_real_actuators(name):
    house = json.loads((ROOT / "config/house.json").read_text(encoding="utf-8"))["rooms"]
    device = {"blinds": "blinds", "thermostat": "thermostat", "audio": "speaker"}
    for cmd in commands_of(scenario(name)):
        assert cmd["level"] in summarize.LEVELS
        targets = [k for k in cmd["expected"] if k not in ("deadline_ticks", "hold_ticks")]
        assert targets
        for actuator in targets:
            kind, where = summarize.split_actuator(actuator)
            assert kind == "light" or house[where][device[kind]], actuator


def test_s4_is_s1_with_disturbances():
    s1, s4 = scenario(S1), scenario(S4)
    normal = json.loads((ROOT / "config/sim.json").read_text(encoding="utf-8"))["noise"]
    assert all(s4[k] == s1[k] for k in ("start_time", "ticks", "weather", "initial_state"))
    assert [e for e in s4["events"] if e["type"] != "fault"] == s1["events"]
    noise = s4["noise"]
    assert all(noise[k] == pytest.approx(2 * normal[k]) for k in ("temp_sd_c", "lux_rel_sd", "pir_false_prob",
                                                                  "contact_flip_prob"))
    assert (noise["dropout_prob"], noise["delay_ticks"], noise["pir_detect_prob"]) == (0.1, 3, 0.8)
    assert {e["fault"] for e in s4["events"] if e["type"] == "fault"} == set(config.FAULT_TYPES)


def test_s3_hold_ends_before_next_command_on_same_device():
    scen = scenario(S3)
    cmds = commands_of(scen)
    for i, cmd in enumerate(cmds):
        end = cmd["tick"] + cmd["expected"].get("deadline_ticks", 3) + cmd["expected"]["hold_ticks"]
        assert end < scen["ticks"]
        assert not [c["text"] for c in cmds[i + 1:] if c["tick"] <= end and set(c["expected"]) & set(cmd["expected"])
                    - {"deadline_ticks", "hold_ticks"}]


def run_silent(name, seed, tmp_path, transport=None):
    run_dir = sim.run(sim.parse_args(["--offline", "--scenario", f"scenarios/{name}.json", "--seed", str(seed),
                                      "--run-id", f"{name}_{seed}", "--runs-dir", str(tmp_path)]), transport=transport)
    return summarize.metrics(summarize.read_events(run_dir / "events.jsonl"))


@pytest.mark.parametrize("seed", run_faza3.SEEDS)
def test_s2_commands_need_an_action(seed, tmp_path, monkeypatch):
    """Bez agentów żadna komenda nie może wyjść „wykonana”: ani przypadkiem, ani dzięki mieszkańcom."""
    monkeypatch.chdir(ROOT)
    m = run_silent(S2, seed, tmp_path)
    assert [c["text"] for c in m["details"]["commands"] if c["ok"] or c["already_ok"]] == []


class ObedientBus:
    """Agent-wyrocznia: zna expected i prawdziwy stan, wykonuje każdą komendę w kroku, w którym padła.
    Służy tylko do sprawdzenia, że oczekiwania są wykonalne."""

    def __init__(self, inbox, name):
        self.inbox, self.expected = inbox, {c["text"]: c["expected"] for c in commands_of(scenario(name))}
        self.pending = []

    def publish(self, topic, payload, qos=0):
        if topic == sim.TOPIC_USER_COMMAND:
            self.pending.append(payload["text"])
        elif topic == sim.TOPIC_VIEWER:  # ten sam krok, zaraz po komendach
            for text in self.pending:
                for actuator, spec in self.expected[text].items():
                    if not actuator.endswith("_ticks"):
                        self.act(actuator, spec, payload)
            self.pending = []

    def act(self, actuator, spec, payload):
        spec = summarize.resolve(spec, *summarize._before(payload["state"], actuator))
        middle = (lambda s: sum(s) / 2 if isinstance(s, list) else s)
        value = {k: middle(v) for k, v in spec.items()} if isinstance(spec, dict) else middle(spec)
        msg = {"value": value, "agent_id": "test", "tick": payload["tick"], "reason": "test"}
        self.inbox.add(f"or/actuators/{actuator}/set", json.dumps(msg).encode())

    def close(self):
        pass


@pytest.mark.parametrize("name", [S1, S2, S3, S4])
def test_every_command_is_feasible(name, tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    m = run_silent(name, 1, tmp_path, lambda inbox, run_id: ObedientBus(inbox, name))
    assert [c for c in m["details"]["commands"] if not c["ok"]] == []
    # stan po poprzednich komendach też nie spełnia następnej z góry (wyjątek: „zostaw światło” w S3)
    assert m["commands_already_ok"] == (1 if name == S3 else 0)
    assert m["unwanted_actions"] == 0  # wykonanie komendy nigdy nie jest niepożądaną akcją


# ---------------------------------------------------------------------------- metryki

def test_relative_change_counts_from_state_at_command():
    expected = {"thermostat_salon": {"change": [0.5, 5]}}
    events = [START, state(0, {"salon": room(setpoint=22.5)}, {}), command(0, expected),
              state(1, {"salon": room(setpoint=22.5)}, {})]
    assert summarize.metrics(events)["command_accuracy_pct"] == 0.0  # 22,5 to nie „cieplej”, gdy tyle już było
    events[-1] = state(1, {"salon": room(setpoint=23)}, {})
    assert summarize.metrics(events)["command_accuracy_pct"] == 100.0


def test_relative_change_respects_device_limits():
    assert summarize.resolve({"change": [10, 100]}, 95) == [100, 100]
    assert summarize.resolve({"change": [-5, -0.5]}, 18, (16, 26)) == [16, 17.5]
    assert summarize.resolve({"on": True, "volume": {"change": [-30, -5]}}, {"volume": 40}) \
        == {"on": True, "volume": [10, 35]}
    assert not summarize.matches(0, summarize.resolve({"change": [0, 10]}, None))  # brak urządzenia


def test_switched_off_audio_is_silent():
    on = room()
    on["audio"] = {"on": True, "volume": 50, "scene": "music"}
    off = room()
    off["audio"] = {"on": False, "volume": 50, "scene": "music"}
    events = [START, state(0, {"salon": on}, {}), command(0, {"audio_salon": {"volume": {"change": [-100, -5]}}}),
              state(1, {"salon": off}, {})]
    assert summarize.metrics(events)["command_accuracy_pct"] == 100.0


def hold_events(lamp):
    """Komenda w kroku 0, potem kolejne stany lampy z listy."""
    return [START, state(0, {"salon": room(lamp_on=False)}, {}),
            command(0, {"hold_ticks": 3, "light_salon": {"on": True}})] + \
           [state(t, {"salon": room(lamp_on=on)}, {}) for t, on in enumerate(lamp, 1)]


def test_hold_ticks():
    m = summarize.metrics(hold_events([False, True, True, True, True, False]))  # od kroku 2 przez 3 kroki
    assert m["command_accuracy_pct"] == 100.0 and m["details"]["commands"][0]["ok_tick"] == 2
    m = summarize.metrics(hold_events([True, True, False, True]))
    assert m["command_accuracy_pct"] == 0.0 and m["details"]["commands"][0]["broken_tick"] == 3
    assert summarize.metrics(hold_events([True, True]))["command_accuracy_pct"] == 100.0  # koniec przebiegu


def test_late_matching_action_is_not_a_reaction():
    def reaction(tick):
        events = [START, state(0, {"salon": room()}, {}), command(0, {"thermostat_salon": 22}),
                  state(tick - 1, {"salon": room()}, {}), action(tick, "thermostat_salon", 22)]
        return summarize.metrics(events)["reaction_ticks"]
    assert reaction(summarize.REACTION_WINDOW) == summarize.REACTION_WINDOW
    assert reaction(summarize.REACTION_WINDOW + 1) is None


def test_accuracy_by_level_uses_scenario_from_log():
    start = json.loads(json.dumps(START))
    start["config"]["scenario"] = {"events": [
        {"type": "command", "time": "17:00", "text": "a", "level": "prosta"},
        {"type": "command", "time": "17:00", "text": "b", "level": "potoczna"}, {"type": "fault", "time": "17:00"}]}
    events = [start, state(0, {"salon": room()}, {}),
              command(0, {"blinds_salon": 0}, text="a"), command(0, {"blinds_salon": 50}, text="b"),
              state(1, {"salon": room(blinds=0)}, {})]
    m = summarize.metrics(events)
    assert m["commands_by_level"] == {"prosta": {"n": 1, "ok": 1}, "potoczna": {"n": 1, "ok": 0}}
    assert (m["accuracy_prosta_pct"], m["accuracy_naturalna_pct"], m["accuracy_potoczna_pct"]) == (100.0, None, 0.0)


def test_rejections_grouped_by_code():
    events = [START, state(0, {"salon": room()}, {}),
              action(1, "thermostat_salon", 40, accepted=False, reason="out_of_range:setpoint"),
              action(1, "blinds_salon", 120, accepted=False, reason="out_of_range:position"),
              action(1, "blinds_salon", 0, accepted=False, reason="stale_command:tick")]
    m = summarize.metrics(events)
    assert m["rejected_by_reason"] == {"out_of_range": 2, "stale_command": 1}
    assert m["details"]["rejected_reasons"] == {"out_of_range:setpoint": 1, "out_of_range:position": 1,
                                                "stale_command:tick": 1}


def test_command_for_whole_house_covers_expected_rooms():
    rooms = {"salon": room(occupants=["p1"]), "kuchnia": room()}
    events = [START, state(0, rooms, {"p1": person("salon")}),
              command(0, {"light_salon": {"on": False}}, where="kuchnia"), action(1, "light_salon", {"on": False})]
    assert summarize.metrics(events)["unwanted_actions"] == 0


def agent_msg(tick, performative, content, cid="c1"):
    return {"type": "agent_msg", "tick": tick, "topic_agent": "x",
            "msg": {"performative": performative, "sender": "a", "receiver": "b", "conversation_id": cid,
                    "content": content, "tick": tick, "reason": "test"}}


def clash(cid, proposed, active, performative):
    """Propozycja i decyzja, w której coś już obowiązywało na tym samym urządzeniu."""
    return [agent_msg(1, "propose", {"type": "proposal", "actuator_id": "light_salon", "value": {"on": False},
                                     "priority": proposed}, cid),
            agent_msg(2, performative, {"type": "decision", "actuator_id": "light_salon", "value": {"on": False},
                                        "priority": "safety",  # zły priorytet w odpowiedzi: liczy się ten z propozycji
                                        "conflict": {"priority": active, "source": "x", "reason": "y"}}, cid)]


def test_conflicts_judged_by_priority_order():
    events = [START, state(0, {"salon": room()}, {}),
              *clash("1", "energy", "command", "reject"),     # dobrze: komenda ważniejsza
              *clash("2", "safety", "command", "accept"),     # dobrze
              *clash("3", "comfort", "command", "accept"),    # źle: komfort przebił komendę
              *clash("4", "comfort", "comfort", "accept"),    # remis: nie oceniamy
              agent_msg(3, "accept", {"type": "decision", "actuator_id": "light_salon", "conflict": None}, "5"),
              {"type": "agent_msg", "tick": 3, "topic_agent": "x", "msg": {"_raw": "{"}}]
    m = summarize.metrics(events)
    assert m["agent_messages"] == 10 and m["conflicts"] == 4
    assert m["conflicts_ok_pct"] == pytest.approx(200 / 3)
    assert [c["ok"] for c in m["details"]["conflicts"]] == [True, True, False, None]


def test_agent_failures_ignore_retained_offline():
    def status(tick, agent_id, value):
        return {"type": "agent_status", "tick": tick, "agent_id": agent_id, "status": value}
    events = [START, state(0, {"salon": room()}, {}),
              status(0, "a", "offline"), status(0, "a", "online"), status(0, "b", "online"), status(5, "a", "offline")]
    assert summarize.metrics(events)["agent_failures"] == 1


@pytest.mark.parametrize("variant", ["agent", "bez_agentow"])
def test_phase2_results_unchanged(variant):
    """Zmiany w ewaluatorze nie mogą ruszyć liczb oddanych w fazie 2."""
    folder = ROOT / "eval/results/faza2" / variant
    saved = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    for old in saved["runs"]:
        new = summarize.metrics(summarize.read_events(folder / "runs" / old["run_id"] / "events.jsonl.gz"))
        old_cmds, new_cmds = old["details"].pop("commands"), new["details"]["commands"]
        assert [{k: n[k] for k in o} for o, n in zip(old_cmds, new_cmds, strict=True)] == old_cmds
        assert old.pop("details")["unwanted"] == new["details"]["unwanted"]
        assert {k: new[k] for k in old} == old


# ---------------------------------------------------------------------------- run_faza3.py

def series(tmp_path, *extra):
    return run_faza3.main(["--out", str(tmp_path / "out"), "--runs-dir", str(tmp_path / "runs"), *extra])


def test_series_without_mas(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # skrypt ma działać z dowolnego katalogu
    rows = series(tmp_path, "--scenarios", "wieczor_filmowy", "--seeds", "1", "2",
                  "--variants", "bez_agentow", "agent_f2", "--jobs", "2")
    assert [(r["variant"], r["seed"]) for r in rows] == [("bez_agentow", 1), ("bez_agentow", 2),
                                                         ("agent_f2", 1), ("agent_f2", 2)]
    out = tmp_path / "out"
    assert {p.name for p in out.iterdir()} == {"runs.csv", "summary.json", "summary.md", "agents.json", "sim.json",
                                               "run_info.json"}
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    entry = summary["aggregate"]["wieczor_filmowy"]["agent_f2"]
    costs = [r["cost_pln"] for r in rows]
    assert entry["stats"]["cost_pln"]["mean"] == pytest.approx((costs[2] + costs[3]) / 2)
    assert entry["vs_baseline"]["cost_pln"]["mean"] == pytest.approx((costs[2] - costs[0] + costs[3] - costs[1]) / 2)
    assert entry["stats"]["cost_pln"]["min"] == min(costs[2:])
    with open(out / "runs.csv", encoding="utf-8", newline="") as f:
        assert len(list(csv.DictReader(f))) == 4
    info = json.loads((out / "run_info.json").read_text(encoding="utf-8"))
    assert info["seeds"] == [1, 2] and info["baseline"] == "bez_agentow" and "commit" in info["git"]
    assert "## wieczor_filmowy" in (out / "summary.md").read_text(encoding="utf-8")


def test_agent_f2_matches_phase2_run(tmp_path):
    """Szyna w pamięci daje te same decyzje co przebiegi fazy 2 przez broker (te same seedy i scenariusz)."""
    rows = series(tmp_path, "--scenarios", "wieczor_filmowy", "--seeds", "1", "2", "3", "--variants", "agent_f2",
                  "--jobs", "1")
    saved = json.loads((ROOT / "eval/results/faza2/agent/summary.json").read_text(encoding="utf-8"))["runs"]
    for new, old in zip(rows, saved, strict=True):
        assert {k: new[k] for k in ("seed", "actions", "cost_pln", "discomfort_min")} \
            == {k: old[k] for k in ("seed", "actions", "cost_pln", "discomfort_min")}


@pytest.fixture
def fake_mas(monkeypatch):
    """Atrapa mas.registry: agent świateł proponuje zgaszenie, koordynator odrzuca, powołując się na komendę."""
    import mas
    from mas.base import Agent

    class Light(Agent):
        role = "light_agent"

        def on_decision(self, tick):
            self.send("propose", "coordinator", {"type": "proposal", "actuator_id": "light_salon",
                                                 "value": {"on": False}, "priority": "energy"}, "test")

    class Coordinator(Agent):
        role = "coordinator"

        def on_message(self, msg):
            self.reply(msg, "reject", {**msg["content"], "type": "decision",
                                       "conflict": {"priority": "command", "source": "test", "reason": "test"}}, "test")

    registry = types.ModuleType("mas.registry")
    registry.AGENT_IDS = ["coordinator", "light_agent"]
    registry.load_config = lambda path: json.loads(open(path, encoding="utf-8").read())
    registry.make_agent = lambda agent_id, cfg: {"coordinator": Coordinator, "light_agent": Light}[agent_id](agent_id, cfg)
    monkeypatch.setitem(sys.modules, "mas.registry", registry)
    monkeypatch.setattr(mas, "registry", registry, raising=False)


def test_mas_variant_messages_and_kill(fake_mas, tmp_path):
    common = ["--scenarios", "wieczor_filmowy", "--seeds", "1", "--variants", "mas", "--jobs", "1"]
    whole = series(tmp_path, *common)[0]
    # 360 kroków, decyzja co 5: 72 propozycje i 72 odpowiedzi, razem z tymi z ostatniego kroku
    assert (whole["agent_messages"], whole["conflicts"], whole["conflicts_ok_pct"]) == (144, 72, 100.0)
    assert whole["agent_failures"] == 0
    killed = series(tmp_path, *common, "--kill", "coordinator@100")[0]
    assert killed["agent_failures"] == 1 and killed["conflicts"] == 20
    info = json.loads((tmp_path / "out" / "run_info.json").read_text(encoding="utf-8"))
    assert info["kills"] == {"coordinator": 100}
    assert "coordinator w kroku 100" in (tmp_path / "out" / "summary.md").read_text(encoding="utf-8")


def test_bad_options_are_refused(fake_mas):
    for argv in (["--scenarios", "nie_ma"], ["--kill", "coordinator"], ["--kill", "ktos@5"],
                 ["--kill", "coordinator@5", "--variants", "bez_agentow"]):
        with pytest.raises(SystemExit):
            run_faza3.parse_args(argv)


def test_partial_series_does_not_overwrite_results(fake_mas):
    assert run_faza3.parse_args([]).out == ROOT / "eval/results/faza3"
    for argv in (["--seeds", "1"], ["--variants", "mas"], ["--kill", "coordinator@5"], ["--transport", "mqtt"]):
        assert run_faza3.parse_args(argv).out == ROOT / "runs/faza3_proba"


def test_last_tick_of_growing_log(tmp_path):
    log = tmp_path / "events.jsonl"
    assert run_faza3.last_tick(log) == -1
    log.write_text('{"type": "run_start"}\n{"type": "state", "tick": 7}\n{"type": "sta', encoding="utf-8")
    assert run_faza3.last_tick(log) == 7
