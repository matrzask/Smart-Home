"""Uruchamia jednego agenta jako klienta MQTT (osobny proces).

Broker sam ogłasza śmierć procesu: przy połączeniu agent zostawia „testament” (last will)
{"status": "offline"} na or/agents/<id>/status. Wiadomości statusu są zachowywane (retain),
więc agent uruchomiony później też wie, kto działa.
"""
import json
import sys
import threading

from mas import messages as m


def _status(agent, status):
    return json.dumps({"agent_id": agent.id, "role": agent.role, "status": status})


def describe(topic, data):
    """Jedna linia na ekran dla wysyłanej wiadomości albo None (stany pokoi co krok pomijamy)."""
    if topic.endswith("/set"):
        value = json.dumps(data["value"], ensure_ascii=False)
        return f"krok {data['tick']}: ROZKAZ {topic.split('/')[2]} = {value} ({data['reason']})"
    if data["content"].get("type") == "room_state":
        return None
    return (f"krok {data['tick']}: {data['performative']} -> {data['receiver']} "
            f"[{data['content'].get('type')}] {data['reason']}")


def run(agent, broker="localhost", port=1883, keep_running=False):
    import paho.mqtt.client as mqtt
    stop = threading.Event()

    def log(text):
        print(f"[{agent.id}] {text}", flush=True)

    def on_connect(client, userdata, flags, reason_code, properties):
        client.subscribe(agent.subscriptions())  # także po ponownym połączeniu
        client.publish(m.status_topic(agent.id), _status(agent, "online"), qos=1, retain=True)

    def on_message(client, userdata, msg):
        try:
            data = json.loads(msg.payload)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return
        for topic, payload, qos in agent.handle(msg.topic, data):
            client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=qos)
            line = describe(topic, payload)
            if line:
                log(line)
        if agent.finished and not keep_running:
            stop.set()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=agent.id)
    client.on_connect = on_connect
    client.on_message = on_message
    client.will_set(m.status_topic(agent.id), _status(agent, "offline"), qos=1, retain=True)
    try:
        client.connect(broker, port, keepalive=10)
    except OSError as e:
        sys.exit(f"Błąd: nie można połączyć z brokerem MQTT {broker}:{port} ({e}). "
                 "Uruchom go poleceniem 'docker compose up -d'.")
    client.loop_start()
    log("działa, czeka na symulator")
    try:
        while not stop.wait(0.2):
            pass
    except KeyboardInterrupt:
        pass
    client.publish(m.status_topic(agent.id), _status(agent, "offline"), qos=1, retain=True).wait_for_publish(2)
    client.loop_stop()
    client.disconnect()
