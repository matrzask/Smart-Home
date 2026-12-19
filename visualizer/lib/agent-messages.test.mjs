import assert from "node:assert/strict";
import { test } from "node:test";
import { concernsRoom, storeAgentMessage, storeAgentStatus, summarize } from "./agent-messages.ts";

const msg = (data, id = data.receiver) => ({ id, data });
const proposal = {
  performative: "propose", sender: "light_agent", receiver: "coordinator", conversation_id: "c1", tick: 10,
  reason: "energia", content: { type: "proposal", actuator_id: "light_salon", value: { on: false }, priority: "energy" },
};
const reject = {
  performative: "reject", sender: "coordinator", receiver: "light_agent", conversation_id: "c1", tick: 10,
  reason: "priority_conflict:command",
  content: {
    type: "decision", actuator_id: "light_salon", value: { on: false }, priority: "energy",
    conflict: { priority: "command", source: "command_agent", reason: "scena MOVIE" },
  },
};

test("groups messages by conversation_id and shows the conflict of a rejected proposal", () => {
  const log = storeAgentMessage(storeAgentMessage([], msg(proposal)), msg(reject));
  assert.equal(log.length, 1);
  assert.equal(log[0].messages.length, 2);
  const summary = summarize(log[0]);
  assert.equal(summary.badge.label, "Odrzucona");
  assert.match(summary.details[0], /komenda/);
  assert.match(summary.details.join("\n"), /scena MOVIE/);
});

test("survives unknown content and non-object payloads", () => {
  let log = storeAgentMessage([], msg({ performative: 7, content: "x" }, "coordinator"));
  log = storeAgentMessage(log, { id: "all", data: [1, 2] });
  log = storeAgentMessage(log, { id: "all", data: null });
  assert.equal(log.length, 3);
  for (const entry of log) assert.equal(typeof summarize(entry).title, "string");
});

test("keeps room_state under its own limit and filters by room", () => {
  let log = storeAgentMessage([], msg(proposal));
  for (let i = 0; i < 100; i++) {
    log = storeAgentMessage(log, msg({
      performative: "inform", sender: "room_agent_kuchnia", receiver: "all", conversation_id: `s${i}`, tick: i,
      reason: "", content: { type: "room_state", room: "kuchnia", mode: "EMPTY" },
    }));
  }
  assert.equal(log.filter((entry) => entry.roomState).length, 60);
  assert.ok(log.some((entry) => entry.conversationId === "c1"));
  assert.ok(concernsRoom(log.find((entry) => entry.conversationId === "c1"), "salon"));
  assert.ok(!concernsRoom(log.find((entry) => entry.conversationId === "c1"), "kuchnia"));
});

test("tracks online/offline and ignores malformed statuses", () => {
  let statuses = storeAgentStatus({}, { id: "coordinator", data: { status: "online" }, retained: true }, null);
  statuses = storeAgentStatus(statuses, { id: "coordinator", data: { status: "offline" }, retained: false }, "2027-01-11T17:06:00");
  statuses = storeAgentStatus(statuses, { id: "coordinator", data: { status: "zombie" } }, null);
  statuses = storeAgentStatus(statuses, { id: 5, data: { status: "online" } }, null);
  assert.deepEqual(statuses, { coordinator: { online: false, since: "2027-01-11T17:06:00" } });
});
