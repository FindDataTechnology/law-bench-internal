// law-bench → CopilotKit runtime transport (change unify-outward-conversation-windows).
//
// The node runtime is mounted single-route: the REQUEST is a JSON envelope
// {method:"agent/run", params:{agentId}, body:<AG-UI RunAgentInput>} and the
// RESPONSE is an AG-UI 1.0 SSE stream. This file owns exactly that seam; the
// conversation kit only folds decoded frames into the shared turn model.
// Plain .mjs so its pure functions can be tested with zero npm install.

/** @typedef {{threadId: string, runId: string, state: unknown, messages: Array<{id: string, role: string, content: string}>, tools: unknown[], context: unknown[], forwardedProps: Record<string, unknown>}} RunInput */

/** The runtime's single-route envelope. Verified against the deployed runtime. */
export function copilotEnvelope(input) {
  return { method: "agent/run", params: { agentId: "copilotkit" }, body: input };
}

/** Split one SSE buffer into complete frames; CopilotKit sends `data: {...}\n\n`. */
export function takeAguiFrames(buffer) {
  const frames = [];
  let rest = buffer;
  let split;
  while ((split = rest.indexOf("\n\n")) >= 0) {
    const block = rest.slice(0, split);
    rest = rest.slice(split + 2);
    const data = block
      .split("\n")
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice(5).trimStart())
      .join("\n");
    if (!data) continue;
    try {
      frames.push(JSON.parse(data));
    } catch {
      // A malformed frame is not a chat error; the run's own events decide it.
    }
  }
  return { frames, rest };
}

/** A FrameSource whose subscribe() performs one run and aborts on teardown. */
export function copilotAguiSource(domain, input) {
  let controller = null;
  return {
    subscribe(handler) {
      if (controller) return () => {};
      controller = new AbortController();
      const signal = controller.signal;
      void (async () => {
        try {
          const res = await fetch("/copilotkit", {
            method: "POST",
            headers: {
              "content-type": "application/json",
              "x-lawbench-domain": domain,
            },
            body: JSON.stringify(copilotEnvelope(input)),
            signal,
          });
          if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);
          const reader = res.body.getReader();
          const decoder = new TextDecoder();
          let rest = "";
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            const parsed = takeAguiFrames(rest + decoder.decode(value, { stream: true }));
            rest = parsed.rest;
            for (const frame of parsed.frames) handler(frame);
          }
        } catch (err) {
          if (!signal.aborted) {
            handler({
              type: "RUN_ERROR",
              message: err instanceof Error ? err.message : "assistant request failed",
              threadId: input.threadId,
              runId: input.runId,
            });
          }
        }
      })();
      return () => controller?.abort();
    },
    close() {
      controller?.abort();
    },
  };
}
