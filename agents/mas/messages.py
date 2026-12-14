"""Wiadomości agent-agent (contracts/api.md, or/agents/<agent_id>/msg).

<agent_id> w temacie to ODBIORCA (jego skrzynka). Wiadomości do wszystkich idą na or/agents/all/msg.
Rodzaj treści jest zawsze w content["type"].
"""

PERFORMATIVES = ("inform", "request", "accept", "reject", "propose")
ALL = "all"

# priorytety konfliktów, od najważniejszego (slajd 07 z fazy 1)
PRIORITIES = ("safety", "command", "comfort", "energy")

T_CLOCK = "or/clock"
T_CONTROL = "or/control"
T_COMMAND = "or/user/command"
T_ALL_MSG = "or/agents/all/msg"
T_ANY_STATUS = "or/agents/+/status"


def msg_topic(receiver):
    return f"or/agents/{receiver}/msg"


def status_topic(agent_id):
    return f"or/agents/{agent_id}/status"


def set_topic(actuator_id):
    return f"or/actuators/{actuator_id}/set"


def ack_topic(actuator_id):
    return f"or/actuators/{actuator_id}/ack"


def sensor_topic(sensor_id):
    return f"or/sensors/{sensor_id}"


def stronger(a, b):
    """Czy priorytet a jest ważniejszy niż b."""
    return PRIORITIES.index(a) < PRIORITIES.index(b)


def build(performative, sender, receiver, content, tick, reason, conversation_id):
    return {"performative": performative, "sender": sender, "receiver": receiver,
            "conversation_id": conversation_id, "content": content, "tick": tick, "reason": reason}


def check(msg):
    """Błąd formatu wiadomości ('missing_field:sender', 'invalid_value:performative') albo None."""
    if not isinstance(msg, dict):
        return "invalid_json"
    for field in ("performative", "sender", "receiver", "conversation_id", "content", "tick", "reason"):
        if field not in msg:
            return f"missing_field:{field}"
    if msg["performative"] not in PERFORMATIVES:
        return "invalid_value:performative"
    for field in ("sender", "receiver", "conversation_id", "reason"):
        if not isinstance(msg[field], str) or not msg[field].strip():
            return f"invalid_value:{field}"
    if isinstance(msg["tick"], bool) or not isinstance(msg["tick"], int):
        return "invalid_value:tick"
    if not isinstance(msg["content"], dict) or not isinstance(msg["content"].get("type"), str):
        return "invalid_value:content"
    return None
