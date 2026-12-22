import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";

const source = readFileSync(new URL("../quantumflow-mvp/features/artifacts.js", import.meta.url));
const {readArtifact} = await import("data:text/javascript;base64," + source.toString("base64"));
const selection = {artifact:"47", role:"frontend", run:"task", path:"src/app.js"};
const file = {id:47, agent_id:"frontend", task_id:"task", target_key:"src/app.js", code_text:"source"};
const missing = () => new Response(null, {status:404});

test("current service uses only the requested detail", async () => {
  const controller = new AbortController();
  const result = await readArtifact(selection, controller.signal, (url, options) => {
    assert.equal(url, "/api/code-artifacts/47");
    assert.equal(options.signal, controller.signal);
    return Response.json(file);
  });
  assert.deepEqual(result, {file, compatible:false});
});

test("older service selects the exact file, not the first version with that path", async () => {
  const calls = [];
  const result = await readArtifact(selection, undefined, url => {
    calls.push(url);
    return calls.length === 1 ? missing() : Response.json([{...file,id:48,code_text:"later"},file]);
  });
  assert.deepEqual(calls, ["/api/code-artifacts/47", "/api/code-artifacts?limit=200"]);
  assert.deepEqual(result, {file, compatible:true});
});

test("missing version never substitutes another file", async () => {
  await assert.rejects(readArtifact(selection, undefined, url =>
    url.includes("?") ? Response.json([{...file,id:48}]) : missing()), /未找到/);
});

test("wrong task, author and path are refused", async () => {
  for (const change of [{task_id:"other"}, {agent_id:"backend"}, {target_key:"other.js"}]) {
    await assert.rejects(readArtifact(selection, undefined, () => Response.json({...file,...change})), /不匹配/);
  }
});

test("permission failures do not query the list", async () => {
  let calls = 0;
  await assert.rejects(readArtifact(selection, undefined, () => {
    calls++;
    return new Response(null, {status:403});
  }), /权限/);
  assert.equal(calls,1);
});
