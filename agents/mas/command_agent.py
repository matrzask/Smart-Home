"""Agent komend: zamienia słowa domownika na intencję i pilnuje, żeby ktoś ją wykonał.

Zwykle prosi o to koordynatora. Gdy koordynator nie działa, sam rozwija intencję na ustawienia tą samą
funkcją i wysyła je prosto do agentów urządzeń, więc komendy działają dalej.
Komendy obsługuje od razu, nie czeka na krok decyzyjny: domownik oczekuje reakcji w kilka minut.
"""
from mas import messages as m
from mas.base import Agent
from mas.coordinator import KnownDevices
from mas.house import ROOMS
from mas.policies import make_policy
from mas.policies.coordinator_rules import common_scene, expand, load_file, settings_by_agent, valid_intent

COORDINATOR = "coordinator"


class CommandAgent(Agent):
    role = "command_agent"

    def __init__(self, cfg, agent_id="command_agent"):
        self.policy = make_policy("command_agent", cfg)
        self.scene_defs = load_file(cfg, "scenes_file")
        super().__init__(agent_id, cfg)

    def reset(self):
        self.rooms = {}      # pokój -> ostatni room_state
        self.seen = set()    # komendy już obsłużone (QoS 1 może dostarczyć wiadomość dwa razy)
        self.devices = KnownDevices(self.p["device"]["confirm_ticks"])  # do „jaśniej” bez koordynatora

    def extra_subscriptions(self):
        return [(m.T_COMMAND, 1)] + KnownDevices.subscriptions()

    def on_sensor(self, kind, room, value, tick):
        self.devices.on_sensor(kind, room, value, tick)

    def on_command(self, data):
        text, room, tick = data.get("text"), data.get("room"), data.get("tick")
        if not isinstance(text, str) or not text.strip() or room not in ROOMS \
                or isinstance(tick, bool) or not isinstance(tick, int):
            return
        if (text, room, tick) in self.seen:
            return
        self.seen.add((text, room, tick))
        result = self.policy.decide({"text": text, "room": room, "tick": tick, "rooms": dict(self.rooms)})
        result = result if isinstance(result, dict) else {}
        intents = result["intents"] if isinstance(result.get("intents"), list) else []
        intents = [i for i in intents if valid_intent(i, self.scene_defs)]
        reason = f"„{text}”: {result.get('reason') or 'bez uzasadnienia'}"
        if not intents:
            self.send("inform", m.ALL, {"type": "not_understood", "room": room, "text": text}, reason)
        elif not self.alive(COORDINATOR):
            self._without_coordinator(self.new_conversation(), intents, room, text)
        else:
            # Koordynator sam czeka na agentów urządzeń do reply_timeout_ticks, więc dajemy mu dwa razy tyle.
            # Z tym samym terminem uznalibyśmy go za martwego przez jedno milczące urządzenie.
            self.send("request", COORDINATOR, {"type": "intent", "intents": intents, "room": room, "text": text},
                      reason, expect_reply=True, deadline=(self.now or 0) + 2 * self.p["reply_timeout_ticks"],
                      intents=intents, room=room, text=text)

    def on_message(self, msg):
        content = msg["content"]
        if content["type"] == "room_state" and content.get("room") in ROOMS:
            self.rooms[content["room"]] = content
        elif content["type"] == "command_result":
            self.close_conversation(msg)

    def on_timeout(self, conversation_id, conv):
        self._without_coordinator(conversation_id, conv["intents"], conv["room"], conv["text"])

    def on_peer(self, agent_id, status):
        if agent_id == COORDINATOR and status == "offline":  # zniknął w trakcie rozmowy
            for key, conv in list(self.conversations.items()):
                del self.conversations[key]
                self.on_timeout(key[0], conv)

    def _without_coordinator(self, cid, intents, room, text):
        why = f"komenda „{text}” (bez koordynatora)"
        for released in [i["rooms"] for i in intents if i["intent"] == "release"]:
            for r in released:
                self.send("inform", m.ALL, {"type": "scene", "room": r, "scene": None}, f"koniec sceny: {why}",
                          conversation_id=cid)
        actions = expand(intents, {"rooms": self.rooms, "devices": self.devices.items}, self.cfg)
        for action in actions:
            self.devices.on_order(action["actuator_id"], action["value"], self.now or 0)
            action["reason"] += " (bez koordynatora)"
        scene = common_scene(actions)
        for agent_id, settings in settings_by_agent(actions).items():
            self.send("request", agent_id, {"type": "settings", "actions": settings, "scene": scene, "room": room},
                      f"scena {scene}, {why}" if scene else why, conversation_id=cid)
