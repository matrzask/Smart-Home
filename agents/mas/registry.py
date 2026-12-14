"""Lista wszystkich agentów MAS i ich tworzenie. Korzysta z niej uruchamianie i ewaluacja."""
import json
from pathlib import Path

from mas.house import DEVICE_AGENT, ROOMS

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "agents.json"

ROOM_PREFIX = "room_agent_"
AGENT_IDS = (*(ROOM_PREFIX + room for room in ROOMS), "command_agent", "coordinator", *DEVICE_AGENT.values())


def load_config(path=DEFAULT_CONFIG):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def make_agent(agent_id, cfg):
    # import dopiero tutaj: proces jednego agenta nie wczytuje kodu pozostałych
    if agent_id not in AGENT_IDS:
        raise ValueError(f"nieznany agent: {agent_id}")
    if agent_id.startswith(ROOM_PREFIX):
        from mas.room_agent import RoomAgent
        return RoomAgent(agent_id[len(ROOM_PREFIX):], cfg)
    if agent_id == "command_agent":
        from mas.command_agent import CommandAgent
        return CommandAgent(cfg)
    if agent_id == "coordinator":
        from mas.coordinator import Coordinator
        return Coordinator(cfg)
    from mas.device_agent import AGENTS
    return AGENTS[agent_id](cfg)
