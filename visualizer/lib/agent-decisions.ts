type Action = { value: unknown; reason: string };
type Result = { accepted: boolean; reason: string; tick: number; sim_time: string };

export type Decision = {
  id: string;
  actuator: string;
  agent: string;
  tick: number;
  action?: Action;
  result?: Result;
};

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function storeDecision(current: Decision[], message: unknown): Decision[] {
  if (!record(message)) return current;
  const { actuator, kind, data } = message;
  if (typeof actuator !== "string" || !record(data)) return current;
  const agent = data.agent_id;
  const tick = kind === "set" ? data.tick : data.request_tick;
  if (typeof agent !== "string" || typeof tick !== "number" || !Number.isInteger(tick) || typeof data.reason !== "string") return current;

  const id = JSON.stringify([actuator, agent, tick]);
  const index = current.findIndex((entry) => entry.id === id);
  const entry: Decision = index < 0 ? { id, actuator, agent, tick } : { ...current[index] };
  if (kind === "set" && "value" in data) {
    entry.action = { value: data.value, reason: data.reason };
  } else if (kind === "ack" && typeof data.accepted === "boolean" && typeof data.tick === "number" && typeof data.sim_time === "string") {
    entry.result = { accepted: data.accepted, reason: data.reason, tick: data.tick, sim_time: data.sim_time };
  } else {
    return current;
  }
  return index < 0 ? [entry, ...current].slice(0, 60) : current.map((item, i) => i === index ? entry : item);
}
