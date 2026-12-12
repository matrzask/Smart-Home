"use client";

import { useEffect, useRef, useState } from "react";
import {
  isSimulatorMessage,
  stateChanges,
  type ObservedEvent,
  type SimulatorMessage,
} from "./simulator";

export function useSimulator() {
  const [broker, setBroker] = useState({
    connected: false,
    message: "Łączenie z brokerem…",
  });
  const [message, setMessage] = useState<SimulatorMessage | null>(null);
  const [receivedAt, setReceivedAt] = useState<Date | null>(null);
  const [stale, setStale] = useState(false);
  const [warning, setWarning] = useState<string | null>(null);
  const [events, setEvents] = useState<ObservedEvent[]>([]);
  const previous = useRef<SimulatorMessage | null>(null);

  useEffect(() => {
    const stream = new EventSource("/api/state");
    let lastReceived = 0;
    stream.addEventListener("broker", (event: MessageEvent<string>) => {
      setBroker(JSON.parse(event.data));
    });
    stream.addEventListener("state", (event: MessageEvent<string>) => {
      const next: unknown = JSON.parse(event.data);
      if (!isSimulatorMessage(next)) {
        setWarning(
          "Odebrana wiadomość nie pasuje do aktualnego formatu stanu domu.",
        );
        return;
      }
      const reset =
        previous.current &&
        (next.tick < previous.current.tick ||
          next.sim_time < previous.current.sim_time);
      const changes = stateChanges(previous.current, next);
      setEvents((current) =>
        [...changes.reverse(), ...(reset ? [] : current)].slice(0, 60),
      );
      previous.current = next;
      setMessage(next);
      lastReceived = Date.now();
      setReceivedAt(new Date(lastReceived));
      setStale(false);
      setWarning(null);
    });
    stream.addEventListener("warning", (event: MessageEvent<string>) => {
      setWarning(JSON.parse(event.data).message);
    });
    stream.onerror = () =>
      setBroker({
        connected: false,
        message: "Połączenie z serwerem przerwane. Ponawianie…",
      });
    const timer = setInterval(() => {
      if (lastReceived) setStale(Date.now() - lastReceived > 10_000);
    }, 1_000);
    return () => {
      clearInterval(timer);
      stream.close();
    };
  }, []);

  return { broker, message, receivedAt, stale, warning, events };
}
