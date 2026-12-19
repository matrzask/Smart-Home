"use client";

import { useEffect, useRef, useState } from "react";
import { storeDecision, type Decision } from "./agent-decisions";
import {
  storeAgentMessage,
  storeAgentStatus,
  type AgentStatuses,
  type Conversation,
} from "./agent-messages";
import {
  isSimulatorMessage,
  stateChanges,
  type ObservedEvent,
  type SimulatorMessage,
} from "./simulator";

import { isClock, isSample, storeSample, type Clock, type Readings } from "./sensor-readings";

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
  const [readings, setReadings] = useState<Readings>({});
  const [clock, setClock] = useState<Clock | null>(null);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [agentStatuses, setAgentStatuses] = useState<AgentStatuses>({});

  useEffect(() => {
    const stream = new EventSource("/api/state");
    let lastReceived = 0;
    let lastClock: Clock | null = null;
    let runId: string | undefined;
    stream.addEventListener("run", (event: MessageEvent<string>) => {
      const run = JSON.parse(event.data);
      if (run?.event !== "start" || typeof run.run_id !== "string") return;
      if (runId === run.run_id && lastClock === null) return;
      runId = run.run_id;
      lastClock = null;
      setClock(null);
      setReadings({});
      setDecisions([]);
      setConversations([]);
    });
    stream.addEventListener("clock", (event: MessageEvent<string>) => {
      const next: unknown = JSON.parse(event.data);
      if (!isClock(next)) return;
      if (lastClock && (next.tick < lastClock.tick || Date.parse(next.sim_time) < Date.parse(lastClock.sim_time))) {
        setReadings({});
        setDecisions([]);
        setConversations([]);
      }
      lastClock = next;
      setClock(next);
    });
    stream.addEventListener("sensor", (event: MessageEvent<string>) => {
      const { id, sample } = JSON.parse(event.data);
      if (typeof id !== "string" || !/^[a-z][a-z0-9_]*$/.test(id) || !isSample(sample)) return;
      setReadings((current) => storeSample(current, id, sample));
    });
    stream.addEventListener("decision", (event: MessageEvent<string>) => {
      const next: unknown = JSON.parse(event.data);
      setDecisions((current) => storeDecision(current, next));
    });
    stream.addEventListener("agent_msg", (event: MessageEvent<string>) => {
      const next: unknown = JSON.parse(event.data);
      setConversations((current) => storeAgentMessage(current, next));
    });
    stream.addEventListener("agent_status", (event: MessageEvent<string>) => {
      const next: unknown = JSON.parse(event.data);
      const simTime = lastClock?.sim_time ?? previous.current?.sim_time ?? null;
      setAgentStatuses((current) => storeAgentStatus(current, next, simTime));
    });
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

  return {
    broker, message, receivedAt, stale, warning, events, readings, clock, decisions,
    conversations, agentStatuses,
  };
}
