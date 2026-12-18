import assert from "node:assert/strict";
import { test } from "node:test";
import { storeDecision } from "./agent-decisions.ts";

const actuator = "thermostat_salon";
const set = { actuator, kind: "set", data: { agent_id: "agent", tick: 5, value: 22, reason: "komfort" } };
const ack = { actuator, kind: "ack", data: { agent_id: "agent", request_tick: 5, tick: 6, sim_time: "2027-01-11T17:06:00", accepted: false, reason: "stale_command" } };

test("updates the pending action without replacing its justification with the rejection reason", () => {
  const pending = storeDecision([], set);
  assert.equal(pending[0].result, undefined);
  const settled = storeDecision(pending, ack);
  assert.equal(settled.length, 1);
  assert.equal(settled[0].action.reason, "komfort");
  assert.equal(settled[0].result.accepted, false);
  assert.equal(settled[0].result.reason, "stale_command");
});

test("pairs an early ACK only with the matching actuator, agent and request tick", () => {
  const otherActuator = { ...set, actuator: "thermostat_kuchnia" };
  const otherAgent = { ...set, data: { ...set.data, agent_id: "another" } };
  const history = [ack, otherActuator, otherAgent, set, set].reduce(storeDecision, []);
  assert.equal(history.length, 3);
  const settled = history.filter((entry) => entry.result);
  assert.equal(settled.length, 1);
  assert.equal(settled[0].action.value, 22);
});
