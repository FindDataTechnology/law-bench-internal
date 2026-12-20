import type { AguiEvent, FrameSource } from "@finddatatechnology/fd-conversation-kit";

export interface RunInput {
  threadId: string;
  runId: string;
  state: unknown;
  messages: Array<{ id: string; role: string; content: string }>;
  tools: unknown[];
  context: unknown[];
  forwardedProps: Record<string, unknown>;
}

export function copilotEnvelope(input: RunInput): {
  method: "agent/run";
  params: { agentId: "copilotkit" };
  body: RunInput;
};

export function takeAguiFrames(buffer: string): { frames: AguiEvent[]; rest: string };

export function copilotAguiSource(domain: string, input: RunInput): FrameSource<AguiEvent>;
