import mqtt, { type MqttClient } from "mqtt";

const topic = "sim/truth/state";

export async function GET(request: Request) {
  // Reading the request signal keeps this streaming route request-time only.
  const signal = request.signal;
  const encoder = new TextEncoder();
  let cleanup = () => {};

  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      let closed = false;
      let client: MqttClient | undefined;
      const heartbeat = setInterval(() => {
        if (!closed) controller.enqueue(encoder.encode(": heartbeat\n\n"));
      }, 15_000);

      function onAbort() {
        if (closed) return;
        cleanup();
        controller.close();
      }

      cleanup = () => {
        if (closed) return;
        closed = true;
        clearInterval(heartbeat);
        signal.removeEventListener("abort", onAbort);
        client?.end(true);
      };

      function send(event: string, data: unknown) {
        if (!closed) {
          controller.enqueue(
            encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`),
          );
        }
      }

      function status(connected: boolean, message: string) {
        send("broker", { connected, message });
      }

      signal.addEventListener("abort", onAbort, { once: true });
      if (signal.aborted) {
        onAbort();
        return;
      }

      status(false, "Łączenie z brokerem…");

      try {
        client = mqtt.connect(process.env.MQTT_URL || "mqtt://127.0.0.1:1883", {
          reconnectPeriod: 2_000,
          connectTimeout: 5_000,
          resubscribe: false,
        });
      } catch {
        status(false, "Nieprawidłowa konfiguracja połączenia MQTT.");
        return;
      }

      client.on("connect", () => {
        client?.subscribe({
          [topic]: { qos: 0 },
          "or/sensors/+": { qos: 0 },
          "or/clock": { qos: 0 },
          "or/control": { qos: 1 },
          "or/actuators/+/set": { qos: 1 },
          "or/actuators/+/ack": { qos: 1 },
          "or/agents/+/msg": { qos: 1 },
          "or/agents/+/status": { qos: 1 },
        }, (error, granted) => {
          if (error || !granted?.length || granted.some((item) => item.qos === 128)) {
            status(false, "Nie udało się zasubskrybować stanu symulatora.");
            return;
          }
          status(true, "Subskrypcja stanu symulatora i rozmów agentów aktywna.");
        });
      });
      client.on("message", (receivedTopic, payload, packet) => {
        try {
          const data: unknown = JSON.parse(payload.toString());
          if (receivedTopic === topic) send("state", data);
          else if (receivedTopic === "or/clock") send("clock", data);
          else if (receivedTopic === "or/control") send("run", data);
          else if (receivedTopic.startsWith("or/actuators/")) {
            const [, , actuator, kind] = receivedTopic.split("/");
            send("decision", { actuator, kind, data });
          } else if (receivedTopic.startsWith("or/agents/")) {
            // Agent id from the topic: the receiver for msg, the reporting agent for status.
            const [, , id, kind] = receivedTopic.split("/");
            send(kind === "status" ? "agent_status" : "agent_msg", { id, data, retained: packet.retain });
          } else if (receivedTopic.startsWith("or/sensors/")) {
            send("sensor", { id: receivedTopic.slice("or/sensors/".length), sample: data });
          }
        } catch {
          send("warning", { message: "Pominięto wiadomość z nieprawidłowym JSON." });
        }
      });
      client.on("error", () => {
        status(false, "Błąd połączenia MQTT. Ponawianie…");
      });
      client.on("close", () => {
        status(false, "Broker MQTT niedostępny. Ponawianie…");
      });
      client.on("reconnect", () => {
        status(false, "Ponawianie połączenia z brokerem…");
      });
    },
    cancel() {
      cleanup();
    },
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
