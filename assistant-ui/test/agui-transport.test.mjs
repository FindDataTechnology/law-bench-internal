// Pure transport-contract checks; no npm packages, runs with `node --test`.
// Mirrors the frames captured live from the deployed CopilotKit runtime.
import assert from "node:assert/strict";
import test from "node:test";

import { copilotEnvelope, takeAguiFrames } from "../src/agui-transport.mjs";

test("single-route envelope keeps the AG-UI run input as its body", () => {
  const body = { threadId: "t", runId: "r", state: {}, messages: [], tools: [], context: [], forwardedProps: {} };
  assert.deepEqual(copilotEnvelope(body), {
    method: "agent/run",
    params: { agentId: "copilotkit" },
    body,
  });
});

test("SSE frames survive chunk boundaries and RUN_ERROR is a real frame", () => {
  const first = 'data: {"type":"RUN_STARTED","threadId":"t","runId":"r"}\n\ndata: {"type":"RUN_';
  const parsed = takeAguiFrames(first);
  assert.equal(parsed.frames.length, 1);
  assert.equal(parsed.frames[0].type, "RUN_STARTED");
  const second = takeAguiFrames(parsed.rest + 'ERROR","message":"Service temporarily unavailable"}\n\n');
  assert.deepEqual(second.frames, [
    { type: "RUN_ERROR", message: "Service temporarily unavailable" },
  ]);
  assert.equal(second.rest, "");
});
