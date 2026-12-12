import mqtt, { type MqttClient } from "mqtt";

/** One non-retained command; never queue or retry controls across reconnects. */
export async function publishMqtt(topic: string, payload: object) {
  return new Promise<void>((resolve, reject) => {
    let client: MqttClient | undefined;
    let finished = false;
    const timer = setTimeout(() => finish(new Error("MQTT timeout")), 5_000);

    function finish(error?: Error) {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      client?.end(true);
      if (error) reject(error);
      else resolve();
    }

    try {
      client = mqtt.connect(process.env.MQTT_URL || "mqtt://127.0.0.1:1883", {
        reconnectPeriod: 0,
        connectTimeout: 4_000,
        queueQoSZero: false,
      });
      client.on("connect", () => {
        client?.publish(
          topic,
          JSON.stringify(payload),
          { qos: 1, retain: false },
          (error) => {
            finish(error ?? undefined);
          },
        );
      });
      client.on("error", (error) => finish(error));
      client.on("close", () => finish(new Error("MQTT disconnected")));
    } catch (error) {
      finish(error instanceof Error ? error : new Error("MQTT error"));
    }
  });
}

export function isSameOrigin(request: Request) {
  const origin = request.headers.get("origin");
  return !origin || origin === new URL(request.url).origin;
}
