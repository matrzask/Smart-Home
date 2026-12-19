"""Szyna w pamięci zamiast brokera: te same agenty i te same wiadomości, ale bez sieci i czekania.

Służy do testów i ewaluacji (cała seria przebiegów trwa minuty zamiast godzin i daje zawsze ten sam
wynik). Symulator dostaje ją jako transport (sim.run(args, transport=...)). Każda wiadomość przechodzi
przez JSON, więc agent nie może dostać niczego, czego nie dałoby się wysłać przez MQTT.
"""
import json
from collections import deque
from functools import lru_cache

from mas import messages as m


@lru_cache(maxsize=None)  # te same tematy wracają co krok
def topic_matches(pattern, topic):
    """Dopasowanie tematu z '+' (jeden poziom), jak w MQTT."""
    a, b = pattern.split("/"), topic.split("/")
    return len(a) == len(b) and all(x in ("+", y) for x, y in zip(a, b))


class LocalBus:
    def __init__(self, agents, inbox, kills=None):
        """kills: {agent_id: krok}, w którym proces agenta „pada” (test odporności)."""
        self.agents = {a.id: a for a in agents}
        self.subs = {a.id: [pattern for pattern, _ in a.subscriptions()] for a in agents}
        self.inbox = inbox
        self.kills = dict(kills or {})
        self.queue = deque()
        for a in agents:
            self._put(m.status_topic(a.id), {"agent_id": a.id, "role": a.role, "status": "online"})
        self._pump()

    def publish(self, topic, payload, qos=0):
        """Wołane przez symulator. Wraca, gdy wszyscy agenci skończyli reagować."""
        if topic == m.T_CLOCK:
            for agent_id, tick in list(self.kills.items()):
                if payload["tick"] >= tick:
                    del self.kills[agent_id]
                    self.kill(agent_id)
        self._put(topic, payload)
        self._pump()

    def kill(self, agent_id):
        """Proces zniknął: broker publikuje jego testament."""
        agent = self.agents.pop(agent_id)
        self._put(m.status_topic(agent_id), {"agent_id": agent_id, "role": agent.role, "status": "offline"})
        self._pump()

    def close(self):
        pass

    def _put(self, topic, payload):
        self.queue.append((topic, json.dumps(payload, ensure_ascii=False)))

    def _pump(self):
        while self.queue:
            topic, raw = self.queue.popleft()
            if topic.startswith("or/agents/") or topic.endswith("/set"):
                self.inbox.add(topic, raw.encode())  # symulator: rozkazy wykonuje, rozmowy tylko zapisuje
            for agent_id, agent in list(self.agents.items()):
                if any(topic_matches(p, topic) for p in self.subs[agent_id]):
                    for out_topic, payload, _ in agent.handle(topic, json.loads(raw)):
                        self._put(out_topic, payload)
