"""Punkt wymiany na fazę 4: moduł decyzyjny agenta wybierany w config/agents.json.

    "policy": {"default": "rules", "command_agent": "rules", "coordinator": "rules"}

Każda polityka to obiekt z jedną metodą decide(beliefs) -> decyzja. beliefs i decyzja to zwykłe
słowniki (da się je zapisać jako JSON), więc w fazie 4 wystarczy dopisać politykę "llm", która
z beliefs zbuduje prompt, a z odpowiedzi modelu tę samą decyzję. Reszta agenta się nie zmienia:
terminy, rozmowy, walidator i wysyłanie rozkazów są poza polityką.
"""
from importlib import import_module

RULES = {
    "command_agent": "mas.policies.command_rules",
    "coordinator": "mas.policies.coordinator_rules",
    "light_agent": "mas.policies.device_rules",
    "blinds_agent": "mas.policies.device_rules",
    "heating_agent": "mas.policies.device_rules",
    "audio_agent": "mas.policies.device_rules",
}


def make_policy(role, cfg):
    name = cfg["policy"].get(role, cfg["policy"]["default"])
    if name == "rules":
        return import_module(RULES[role]).make(role, cfg)
    if name == "llm":
        raise NotImplementedError(f"policy: llm dla {role} dojdzie w fazie 4 (docs/llm.md)")
    raise ValueError(f"config/agents.json: nieznana polityka '{name}' dla {role}")
