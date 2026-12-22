import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";

const source = readFileSync(new URL("../quantumflow-mvp/features/trace.js", import.meta.url), "utf8");
const { traceFor } = await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"));
const event = type => ({type, task_id:"T", agent_id:"backend"});
const tasks = [{id:"T", status:"active"}];

test("other tasks cannot advance the current task", () => {
  const events = [event("project_analysis"), {...event("collab_done"),task_id:"other"}];
  assert.deepEqual(traceFor({tasks,events}).states, ["running", ...Array(5).fill("waiting")]);
});
test("skipped reviews remain visible on archived tasks", () => {
  const events = ["project_analysis","parallel_dev","peer_skipped","qa_started","review_skipped","verification_started","collab_done"].map(event);
  const queue = {archived_recent:[{id:"T",status:"done"}]};
  assert.deepEqual(traceFor({queue, events}).states, ["done","done","skipped","done","skipped","done"]);
});
test("changes reopen implementation, QA, and review; a block is not a success", () => {
  const events = ["project_analysis","parallel_dev","peer_pass","qa_started","review_arbitration","revision"].map(event);
  assert.deepEqual(traceFor({tasks,events}).states, ["done","running","done","waiting","waiting","waiting"]);
  events.push(event("qa_started"),event("review_arbitration"),event("blocked"));
  assert.equal(traceFor({tasks:[{id:"T",status:"blocked"}], events}).states[4],"blocked");
});

test("pinned runs keep their own evidence when the global feed rolls over", () => {
  const saved = [{id:"old", status:"blocked", events:[{...event("qa_started"),task_id:"old"}]}];
  const snapshot = {tasks, saved, events:[event("parallel_dev")]};
  assert.equal(traceFor(snapshot,"old").states[3],"blocked");
  assert.equal(traceFor(snapshot).states[1],"running");
  assert.equal(traceFor(snapshot,"old").events.length,1);
});

test("runtime repair invalidates stale verification until rechecked", () => {
  const events = ["project_analysis","parallel_dev","implementation_ready","qa_started","review_arbitration","review_passed","verification_started","runtime_revision"].map(event);
  assert.deepEqual(traceFor({tasks,events}).states, ["done","running","done","done","waiting","waiting"]);
  events.push(event("review_arbitration"), event("review_passed"), event("verification_started"));
  assert.deepEqual(traceFor({tasks,events}).states, ["done","done","done","done","done","running"]);
});

test("a blocked review return is assigned to review even with truncated history", () => {
  const events = [event("review_returned"),event("blocked")];
  assert.equal(traceFor({tasks:[{id:"T",status:"blocked"}],events}).states[4], "blocked");
});
