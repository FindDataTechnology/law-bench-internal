// ChatKit renderer for the law-bench domain assistant. The transport is the
// same /copilotkit proxy and MCP-backed runtime as CopilotPopup; only the
// window renders through the shared conversation model (task 3.2).

import { useMemo, useState } from "react";
import {
  AssistantTurn,
  ChatHeader,
  Composer,
  StatusLine,
  ToolBlock,
  UserTurn,
  useConversationSnapshot,
} from "@finddatatechnology/chat-kit";
import {
  attachAgui,
  createMemoryController,
  type Block,
  type Turn,
} from "@finddatatechnology/fd-conversation-kit";
import { copilotAguiSource, type RunInput } from "./agui-transport.mjs";
import "./chatkit.css";

/** AG-UI messages carry the wire text; visible text stays the user's own. */
function messagesFor(turns: readonly Turn[], wire: string): RunInput["messages"] {
  let lastUser: Turn | null = null;
  for (const turn of turns) if (turn.role === "user") lastUser = turn;
  const messages: RunInput["messages"] = [];
  for (const turn of turns) {
    if (turn.role === "user") {
      messages.push({
        id: turn.id,
        role: "user",
        content: turn === lastUser ? wire : turn.text,
      });
      continue;
    }
    const content = turn.blocks
      .filter((block): block is Extract<Block, { kind: "text" }> => block.kind === "text")
      .map((block) => block.text)
      .join("")
      .trim();
    if (content) messages.push({ id: turn.id, role: "assistant", content });
  }
  return messages;
}

export function ChatKitIsland({ domainKey }: { domainKey: string }) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState<Record<number, boolean>>({});
  const threadId = useMemo(() => `lawbench-${domainKey}-${crypto.randomUUID()}`, [domainKey]);
  const controller = useMemo(() => {
    let detach: (() => void) | null = null;
    const memory = createMemoryController({
      onSend: (wire) => {
        detach?.();
        const input: RunInput = {
          threadId,
          runId: crypto.randomUUID(),
          state: {},
          messages: messagesFor(memory.getSnapshot().turns, wire),
          tools: [],
          context: [],
          forwardedProps: {},
        };
        detach = attachAgui(copilotAguiSource(domainKey, input), memory);
      },
      onStop: () => {
        detach?.();
        detach = null;
      },
    });
    return memory;
  }, [domainKey, threadId]);
  const snapshot = useConversationSnapshot(controller);
  const turns = snapshot.turns as readonly Turn[];

  return (
    <section className="lawbench-chatkit" data-domain={domainKey} data-testid="lawbench-chatkit">
      <ChatHeader slice={{ title: "Law Bench 助手", presetLabel: "law-bench" }} />
      <div className="lawbench-chatkit-turns">
        {turns.map((turn, index) =>
          turn.role === "user" ? (
            <UserTurn key={turn.id} text={turn.text} />
          ) : (
            <AssistantTurn
              key={turn.id}
              controller={controller}
              turnIndex={index}
              assistantName="助手"
              labels={{ thinking: "正在整理回答…", interrupted: "回答已中断" }}
              renderBlock={(block, blockIndex) => {
                const b = block as Block;
                if (b.kind === "thinking") {
                  return (
                    <div key={blockIndex} className="fd-turn-note" data-kind="thinking">
                      {b.text}
                    </div>
                  );
                }
                if (b.kind === "tool") {
                  return (
                    <ToolBlock
                      key={blockIndex}
                      block={{
                        name: b.name,
                        args: b.args,
                        state: b.state,
                        result: b.result,
                        partial: b.partial,
                        open: open[blockIndex] ?? false,
                      }}
                      onToggle={() =>
                        setOpen((prev) => ({ ...prev, [blockIndex]: !prev[blockIndex] }))
                      }
                    />
                  );
                }
                return null;
              }}
            />
          ),
        )}
      </div>
      <StatusLine
        state={snapshot.streaming ? "running" : snapshot.status === "disconnected" ? "failed" : "idle"}
        label={snapshot.streaming ? "助手正在回答" : snapshot.status === "disconnected" ? "连接已断开" : "就绪"}
      />
      <Composer
        controller={controller}
        value={text}
        onChange={setText}
        placeholder="例如：帮我生成一份农产品买卖合同（ pro_a 立场）…"
      />
    </section>
  );
}
