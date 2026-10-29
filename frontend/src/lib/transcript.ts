// Folds run events into message parts. Mirrors backend/app/agent/transcript.py so a
// reloaded conversation renders exactly like the live stream did.
import type { AssetRef, Part, RunEvent, Todo, Usage } from "./api";

type Container = Part[];
type ToolLike = Extract<Part, { type: "tool" } | { type: "subagent" }>;

export class Transcript {
  parts: Part[] = [];
  todos: Todo[] | null = null;
  usage: Usage | null = null;
  private byId = new Map<string, ToolLike>();

  private container(agent?: string): Container {
    if (!agent || agent === "main") return this.parts;
    const sub = this.byId.get(agent);
    return sub && sub.type === "subagent" ? sub.parts : this.parts;
  }

  private appendText(agent: string | undefined, kind: "text" | "reasoning", text: string) {
    const c = this.container(agent);
    const last = c[c.length - 1];
    if (last && last.type === kind) last.text += text;
    else c.push({ type: kind, text });
  }

  apply(ev: RunEvent): void {
    const agent = ev.agent as string | undefined;
    switch (ev.type) {
      case "message.delta":
        this.appendText(agent, "text", ev.text as string);
        break;
      case "reasoning.delta":
        this.appendText(agent, "reasoning", ev.text as string);
        break;
      case "tool.called": {
        const part: ToolLike = {
          type: "tool",
          id: ev.id as string,
          name: ev.name as string,
          args: (ev.args as Record<string, unknown>) ?? {},
          status: "running",
          output: null,
        };
        this.container(agent).push(part);
        this.byId.set(part.id, part);
        break;
      }
      case "subagent.started": {
        const part: ToolLike = {
          type: "subagent",
          id: ev.id as string,
          subagent_type: (ev.subagent_type as string) ?? "general-purpose",
          description: (ev.description as string) ?? "",
          status: "running",
          output: null,
          parts: [],
        };
        this.container(agent).push(part);
        this.byId.set(part.id, part);
        break;
      }
      case "tool.result":
      case "subagent.finished": {
        const part = this.byId.get(ev.id as string);
        if (part) {
          part.status = ev.ok === false ? "error" : "done";
          part.output = (ev.output as string) ?? null;
        }
        break;
      }
      case "todos.updated":
        if (!agent || agent === "main") this.todos = (ev.todos as Todo[]) ?? [];
        break;
      case "approval.required": {
        const names = new Set(((ev.action_requests as { name: string }[]) ?? []).map((a) => a.name));
        for (const p of this.byId.values())
          if (p.type === "tool" && p.status === "running" && names.has(p.name)) p.status = "awaiting_approval";
        this.parts.push({
          type: "approval",
          approval_id: ev.approval_id as string,
          action_requests: (ev.action_requests as never) ?? [],
          review_configs: (ev.review_configs as never) ?? [],
          status: "pending",
        });
        break;
      }
      case "usage":
        this.usage = ev as unknown as Usage;
        break;
      case "question.required": {
        for (const p of this.byId.values())
          if (p.type === "tool" && p.status === "running" && p.name === "ask_question") p.status = "awaiting_answer";
        this.parts.push({
          type: "question",
          question_id: ev.question_id as string,
          questions: (ev.questions as never) ?? [],
          status: "pending",
          answers: null,
        });
        break;
      }
      case "asset.created":
      case "asset.updated":
        // Outputs for the merchant: always top level, even when a helper made them.
        this.parts.push({ type: "asset", asset: ev.asset as AssetRef, created: ev.type === "asset.created" });
        break;
      case "error":
        this.parts.push({ type: "error", message: (ev.message as string) ?? "Something went wrong" });
        break;
    }
  }
}
