"""Uruchamianie MAS: rejestr agentów, skrypty procesów (bez brokera) i przebieg symulatora z 12 agentami."""
import json
import os
import socket
import subprocess
import sys
import time

import pytest

from helpers import ROOT

sys.path.insert(0, str(ROOT / "agents"))
import run_mas  # noqa: E402
from mas import messages as m  # noqa: E402
from mas import registry  # noqa: E402
from mas.house import DEVICE_AGENT, ROOMS  # noqa: E402
from mas.local_bus import LocalBus  # noqa: E402

SLEEPER = "import time; time.sleep(60)"


@pytest.fixture
def free_port():
    """Port, na którym na pewno nikt nie słucha."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------------------- rejestr

def test_agent_ids():
    assert len(registry.AGENT_IDS) == len(set(registry.AGENT_IDS)) == 12
    assert registry.AGENT_IDS[:6] == tuple(f"room_agent_{r}" for r in ROOMS)
    assert registry.AGENT_IDS[6:8] == ("command_agent", "coordinator")
    assert registry.AGENT_IDS[8:] == tuple(DEVICE_AGENT.values())


def test_every_agent_can_be_made():
    cfg = registry.load_config()
    for agent_id in registry.AGENT_IDS:
        assert registry.make_agent(agent_id, cfg).id == agent_id
    with pytest.raises(ValueError):
        registry.make_agent("ogrodnik", cfg)


# ---------------------------------------------------------------------------- procesy

def script(name, *args):
    return subprocess.run([sys.executable, str(ROOT / "agents" / name), *args], capture_output=True, timeout=60,
                          env={**os.environ, "PYTHONUTF8": "1"}, encoding="utf-8")


@pytest.mark.parametrize("name, args", [("run_agent.py", ["--agent", "coordinator"]), ("run_mas.py", [])])
def test_missing_broker_is_one_clear_error(name, args, free_port):
    start = time.time()
    result = script(name, *args, "--broker", "127.0.0.1", "--port", str(free_port))
    assert result.returncode == 1
    assert "nie można połączyć z brokerem" in result.stderr and "Traceback" not in result.stderr
    assert time.time() - start < 30


def test_unknown_agent_name_is_refused():
    assert script("run_agent.py", "--agent", "ogrodnik").returncode == 2


@pytest.fixture
def fake_mas(tmp_path, monkeypatch):
    """Zamiast agentów zwykłe śpiące procesy i osobny plik z PID-ami."""
    fake = tmp_path / "run_agent.py"
    fake.write_text(SLEEPER, encoding="utf-8")
    monkeypatch.setattr(run_mas, "AGENT_SCRIPT", fake)
    monkeypatch.setattr(run_mas, "PID_FILE", tmp_path / "mas_pids.json")
    started = []
    spawn = run_mas.spawn
    monkeypatch.setattr(run_mas, "spawn", lambda *a: started.append(spawn(*a)) or started[-1])
    yield started
    for proc in started:
        proc.kill()
        proc.wait()


def test_stop_list_and_start_one_agent(fake_mas, capsys):
    options = ["--broker", "10.0.0.1", "--keep-running"]
    for agent_id in ("coordinator", "light_agent"):
        run_mas.start_agent(agent_id)
    run_mas.write_state(options, run_mas.read_state()["pids"])

    run_mas.main(["--stop", "coordinator"])
    fake_mas[0].wait(10)
    assert run_mas.alive_agents(run_mas.read_state()) == ["light_agent"]
    capsys.readouterr()
    run_mas.main(["--list"])
    lines = {line.split()[0]: line for line in capsys.readouterr().out.splitlines()}
    assert "nie działa" in lines["coordinator"] and "nie działa" not in lines["light_agent"]

    run_mas.main(["--start", "coordinator"])
    assert fake_mas[-1].args[2:] == ["--agent", "coordinator", *options]  # te same opcje co na początku
    assert set(run_mas.alive_agents(run_mas.read_state())) == {"coordinator", "light_agent"}


def test_start_twice_and_stop_dead_are_refused(fake_mas):
    run_mas.start_agent("coordinator")
    with pytest.raises(SystemExit, match="już działa"):
        run_mas.start_agent("coordinator")
    with pytest.raises(SystemExit, match="nie działa"):
        run_mas.stop_agent("light_agent")
    with pytest.raises(SystemExit, match="już działają"):
        run_mas.run_all([])


def test_ctrl_c_stops_everyone_also_restarted_agent(fake_mas, monkeypatch):
    monkeypatch.setattr(run_mas, "STOP_TIMEOUT_S", 0.2)
    monkeypatch.setattr(registry, "AGENT_IDS", ("coordinator", "light_agent"))

    class Clock:
        """Po pierwszym obiegu pętli: restart koordynatora z „drugiego terminala”, potem Ctrl+C."""
        time = staticmethod(time.time)
        calls = 0

        def sleep(self, s):
            self.calls += 1
            if self.calls == 1:
                run_mas.stop_agent("coordinator")
                fake_mas[0].wait(10)
                run_mas.start_agent("coordinator")
                raise KeyboardInterrupt
            time.sleep(s)
    monkeypatch.setattr(run_mas, "time", Clock())
    assert run_mas.run_all(["--port", "1"]) == 0
    for proc in fake_mas:
        proc.wait(10)
    assert len(fake_mas) == 3 and run_mas.read_state()["options"] == ["--port", "1"]


def test_reused_pid_is_not_our_agent(fake_mas):
    """Plik po poprzednim uruchomieniu, a pod numerem koordynatora działa już inny program."""
    run_mas.start_agent("coordinator")
    state = run_mas.read_state()
    state["started"]["coordinator"] = "dawno temu"
    run_mas.PID_FILE.write_text(json.dumps(state), encoding="utf-8")
    assert run_mas.alive_agents(run_mas.read_state()) == []
    with pytest.raises(SystemExit, match="nie działa"):
        run_mas.stop_agent("coordinator")
    assert fake_mas[0].poll() is None


def test_pid_file_broken_or_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(run_mas, "PID_FILE", tmp_path / "mas_pids.json")
    assert run_mas.read_state() == {"options": [], "pids": {}, "started": {}}
    run_mas.PID_FILE.write_text("{zepsuty", encoding="utf-8")
    assert run_mas.read_state() == {"options": [], "pids": {}, "started": {}}


# ---------------------------------------------------------------------------- 12 prawdziwych agentów

@pytest.fixture
def run_house(tmp_path, monkeypatch):
    import sim
    monkeypatch.chdir(ROOT)

    def run(kills=None, run_id="mas"):
        cfg = registry.load_config()

        def transport(inbox, _):
            return LocalBus([registry.make_agent(a, cfg) for a in registry.AGENT_IDS], inbox, kills)
        sim.run(sim.parse_args(["--seed", "101", "--run-id", run_id, "--runs-dir", str(tmp_path),
                                "--scenario", "scenarios/wieczor_filmowy.json"]), transport=transport)
        lines = (tmp_path / run_id / "events.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]
    return run


def salon_at(events, tick):
    return next(e["state"]["rooms"]["salon"] for e in events if e["type"] == "state" and e["tick"] == tick)


def test_movie_command_with_real_agents(run_house):
    events = run_house()
    talks = [e["msg"] for e in events if e["type"] == "agent_msg"]
    assert all(m.check(x) is None for x in talks)
    intent = next(x for x in talks if x["content"]["type"] == "intent")
    talk = [x for x in talks if x["conversation_id"] == intent["conversation_id"]]
    assert talk[-1]["content"]["type"] == "command_result" and talk[-1]["content"]["status"] == "done"
    assert {x["tick"] for x in talk} == {180}
    salon = salon_at(events, 185)  # termin z scenariusza: 5 kroków po komendzie
    assert salon["lamp"]["on"] and salon["lamp"]["brightness"] <= 30
    assert salon["blinds_pos"] <= 10 and salon["audio"]["on"] and salon["audio"]["scene"] == "movie"
    actions = [e for e in events if e["type"] == "action"]
    assert actions and all(a["accepted"] for a in actions)


def test_movie_command_without_coordinator(run_house):
    events = run_house(kills={"coordinator": 120}, run_id="bez_koordynatora")
    assert not any(e["msg"].get("sender") == "coordinator" and e["tick"] > 121
                   for e in events if e["type"] == "agent_msg")
    salon = salon_at(events, 185)
    assert salon["lamp"]["brightness"] <= 30 and salon["blinds_pos"] <= 10 and salon["audio"]["scene"] == "movie"
    assert all(e["accepted"] for e in events if e["type"] == "action")
