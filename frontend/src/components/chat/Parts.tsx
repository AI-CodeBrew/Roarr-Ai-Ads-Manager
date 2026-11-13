import {
  Ban,
  Bot,
  Brain,
  Check,
  Clapperboard,
  ChevronRight,
  CircleAlert,
  Clock,
  Eye,
  FilePen,
  Film,
  FileSearch,
  FileText,
  FolderOpen,
  Globe,
  ImageIcon,
  ListChecks,
  Loader2,
  Megaphone,
  MessageCircleQuestion,
  Palette,
  Store,
  Terminal,
  Workflow,
  Wrench,
  X,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import type { Part, Todo, ToolStatus } from "../../lib/api";
import { describeAction } from "../../lib/approvals";
import { assetRefs, latestRefs } from "../../lib/assets";
import AssetCard from "../assets/AssetCard";
import Markdown from "../Markdown";
import { TodoList } from "./TodoPanel";

type ToolPart = Extract<Part, { type: "tool" }>;
type SubagentPart = Extract<Part, { type: "subagent" }>;

const str = (v: unknown) => (typeof v === "string" ? v : "");
const firstLine = (s: string) => {
  const line = s.split("\n").find((l) => l.trim() && !l.trim().startsWith("#")) ?? "";
  return line.length > 80 ? `${line.slice(0, 80)}…` : line;
};

const TOOLS: Record<string, { running: string; done: string; icon: typeof Wrench; detail?: (a: Record<string, unknown>) => string }> = {
  ls: { running: "Listing files", done: "Listed files", icon: FolderOpen, detail: (a) => str(a.path) },
  read_file: { running: "Reading", done: "Read", icon: FileText, detail: (a) => str(a.file_path) },
  write_file: { running: "Writing", done: "Wrote", icon: FilePen, detail: (a) => str(a.file_path) },
  edit_file: { running: "Editing", done: "Edited", icon: FilePen, detail: (a) => str(a.file_path) },
  glob: { running: "Finding files", done: "Found files", icon: FileSearch, detail: (a) => str(a.pattern) },
  grep: { running: "Searching files", done: "Searched files", icon: FileSearch, detail: (a) => str(a.pattern) },
  execute: { running: "Running code", done: "Ran code", icon: Terminal, detail: (a) => firstLine(str(a.command)) },
  web_search: { running: "Searching the web", done: "Searched the web", icon: Globe, detail: (a) => str(a.query) },
  web_fetch: {
    running: "Reading pages",
    done: "Read pages",
    icon: Globe,
    detail: (a) => (Array.isArray(a.urls) ? a.urls.map((u) => String(u).replace(/^https?:\/\//, "")).join(", ") : ""),
  },
  shopify_write: { running: "Changing Shopify", done: "Changed Shopify", icon: Store, detail: (a) => str(a.reason) },
  meta_write: { running: "Changing Meta ads", done: "Changed Meta ads", icon: Megaphone, detail: (a) => str(a.reason) },
  generate_image: {
    running: "Generating image",
    done: "Generated image",
    icon: ImageIcon,
    detail: (a) => str(a.title) || str(a.prompt),
  },
  generate_video: {
    running: "Making video",
    done: "Made video",
    icon: Film,
    detail: (a) => str(a.title) || str(a.prompt),
  },
  save_image_plan: {
    running: "Planning images",
    done: "Planned images",
    icon: Palette,
    detail: (a) =>
      [str(a.title), Array.isArray(a.images) ? `${a.images.length} ${a.images.length === 1 ? "image" : "images"}` : ""]
        .filter(Boolean)
        .join(" · "),
  },
  get_image_plan: { running: "Reading the image plan", done: "Read the image plan", icon: Palette, detail: (a) => str(a.plan_id) },
  render_image_plan: {
    running: "Rendering images",
    done: "Rendered images",
    icon: ImageIcon,
    detail: (a) => (Array.isArray(a.images) && a.images.length ? `image ${a.images.join(", ")}` : str(a.plan_id)),
  },
  save_video_plan: {
    running: "Planning the video",
    done: "Planned the video",
    icon: Clapperboard,
    detail: (a) => {
      const segs = Array.isArray(a.segments) ? (a.segments as { duration?: number }[]) : [];
      const secs = segs.reduce((n, sg) => n + (Number(sg.duration) || 0), 0);
      return [str(a.title), segs.length ? `${segs.length} ${segs.length === 1 ? "segment" : "segments"}, ${secs} s` : ""]
        .filter(Boolean)
        .join(" · ");
    },
  },
  get_video_plan: { running: "Reading the video plan", done: "Read the video plan", icon: Clapperboard, detail: (a) => str(a.plan_id) },
  render_video_plan: {
    running: "Rendering the video",
    done: "Rendered the video",
    icon: Film,
    detail: (a) => (a.from_segment ? `from segment ${String(a.from_segment)}` : str(a.plan_id)),
  },
  view_video: { running: "Watching the video", done: "Watched the video", icon: Eye },
  view_image: {
    running: "Looking at images",
    done: "Looked at images",
    icon: Eye,
    detail: (a) => (Array.isArray(a.images) ? `${a.images.length} ${a.images.length === 1 ? "image" : "images"}` : ""),
  },
  create_document: { running: "Writing document", done: "Wrote document", icon: FileText, detail: (a) => str(a.title) },
  update_document: {
    running: "Updating document",
    done: "Updated document",
    icon: FilePen,
    detail: (a) =>
      Array.isArray(a.edits) ? `${a.edits.length} ${a.edits.length === 1 ? "edit" : "edits"}` : a.content ? "Rewrite" : "",
  },
  read_document: { running: "Reading document", done: "Read document", icon: FileText },
  write_todos: {
    running: "Updating the plan",
    done: "Updated the plan",
    icon: ListChecks,
    detail: (a) => (Array.isArray(a.todos) ? `${a.todos.length} tasks` : ""),
  },
};

function humanize(name: string) {
  const s = name.replace(/_/g, " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function toolTitle(name: string, status: ToolStatus) {
  const t = TOOLS[name];
  if (!t) return humanize(name);
  return status === "running" ? t.running : t.done;
}

function StatusIcon({ status }: { status: ToolStatus }) {
  switch (status) {
    case "running":
      return <Loader2 className="spin size-3.5 text-agent" />;
    case "done":
      return <Check className="size-3.5 text-success" strokeWidth={2.5} />;
    case "error":
      return <X className="size-3.5 text-danger" />;
    case "awaiting_approval":
      return <Clock className="size-3.5 text-warn" />;
    case "awaiting_answer":
      return <MessageCircleQuestion className="size-3.5 text-link" />;
    case "cancelled":
      return <Ban className="size-3.5 text-faint" />;
  }
}

function Pre({ label, children }: { label: string; children: string }) {
  return (
    <div className="mt-1.5">
      <p className="mb-1 text-[11px] font-medium tracking-[0.06em] text-faint uppercase">{label}</p>
      <pre className="max-h-64 overflow-auto rounded-lg border border-line bg-paper px-3 py-2 font-mono text-[12px] leading-relaxed whitespace-pre-wrap text-ink/80">
        {children}
      </pre>
    </div>
  );
}

/** Expandable details for a tool step, or null when there's nothing worth opening. Asset tools never
 *  show the asset itself here: it opens in the asset panel. */
function toolDetails(part: ToolPart): ReactNode {
  const failed = part.status === "error";
  if (part.name === "save_image_plan" && Array.isArray(part.args.images)) {
    const planned = part.args.images as { label?: string; prompt?: string }[];
    return <Pre label="Prompts">{planned.map((im, i) => `${i + 1}. ${im.label ?? ""}\n${im.prompt ?? ""}`).join("\n\n")}</Pre>;
  }
  if (part.name === "render_image_plan" && (part.status === "error" || /Failed:|No image plan|Render image 1/.test(part.output ?? ""))) {
    return <Pre label="Result">{part.output ?? ""}</Pre>;
  }
  if (part.name === "save_video_plan" && Array.isArray(part.args.segments)) {
    const planned = part.args.segments as { label?: string; duration?: number; prompt?: string }[];
    return (
      <Pre label="Prompts">
        {planned.map((sg, i) => `${i + 1}. ${sg.label ?? ""} (${sg.duration ?? "?"} s)\n${sg.prompt ?? ""}`).join("\n\n")}
      </Pre>
    );
  }
  if (part.name === "render_video_plan" && (failed || /failed|stopped|No video plan|Quality check found/.test(part.output ?? ""))) {
    return <Pre label="Result">{part.output ?? ""}</Pre>;
  }
  if (part.name === "generate_video") {
    return (
      <>
        <Pre label="Prompt">{str(part.args.prompt)}</Pre>
        {failed || /^(Couldn't|Video generation|No video|At most)/.test(part.output ?? "") ? (
          <Pre label="Result">{part.output ?? ""}</Pre>
        ) : null}
      </>
    );
  }
  if (part.name === "generate_image") {
    return (
      <>
        <Pre label="Prompt">{str(part.args.prompt)}</Pre>
        {failed || /^(Couldn't|Can't|Image generation|No image)/.test(part.output ?? "") ? (
          <Pre label="Result">{part.output ?? ""}</Pre>
        ) : null}
      </>
    );
  }
  if (part.name === "create_document" || part.name === "update_document" || part.name === "read_document") {
    const problem = failed || (part.output != null && !/^(Created|Updated|# Document)/.test(part.output));
    if (part.name === "update_document" && Array.isArray(part.args.edits) && !problem) {
      const edits = part.args.edits as { old_text?: string; new_text?: string }[];
      return (
        <Pre label="Changes">{edits.map((e) => `- ${e.old_text ?? ""}\n+ ${e.new_text ?? ""}`).join("\n\n")}</Pre>
      );
    }
    return problem ? <Pre label={failed ? "Error" : "Result"}>{part.output ?? ""}</Pre> : null;
  }
  const todos = part.name === "write_todos" && Array.isArray(part.args.todos) ? (part.args.todos as Todo[]) : null;
  if (todos) return <div className="py-1"><TodoList todos={todos} /></div>;
  return (
    <>
      {part.name === "execute" ? (
        <Pre label="Code">{str(part.args.command)}</Pre>
      ) : (
        <Pre label="Input">{JSON.stringify(part.args, null, 2)}</Pre>
      )}
      {part.output != null ? (
        <Pre label={part.status === "error" ? "Error" : part.name === "execute" ? "Output" : "Result"}>{part.output}</Pre>
      ) : null}
      {part.status === "awaiting_approval" ? <p className="mt-1.5 text-sm text-warn">Waiting for your approval</p> : null}
    </>
  );
}

/** One step on the timeline: a marker on the line, a title row, and optional details that expand. */
function Step({
  icon: Icon,
  title,
  detail,
  status,
  children,
  defaultOpen = false,
  plainDetail = false,
}: {
  icon: typeof Wrench;
  title: ReactNode;
  detail?: string;
  status?: ToolStatus;
  children?: ReactNode;
  defaultOpen?: boolean;
  plainDetail?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const expandable = !!children;
  return (
    <li className="relative pb-3 last:pb-0">
      <span
        className={`absolute top-0 -left-[28px] grid size-6 place-items-center rounded-full border bg-canvas ${
          status === "running" ? "border-agent/50 text-agent" : status === "error" ? "border-danger/40 text-danger" : "border-line text-muted"
        }`}
      >
        <Icon className="size-3" />
      </span>
      <button
        type="button"
        disabled={!expandable}
        onClick={() => setOpen((o) => !o)}
        aria-expanded={expandable ? open : undefined}
        className="group flex min-h-6 w-full min-w-0 items-center gap-1.5 text-left text-[13.5px] text-muted enabled:hover:text-ink"
      >
        <span className={`shrink-0 whitespace-nowrap ${status === "running" ? "font-medium text-ink" : "text-ink/85"}`}>{title}</span>
        {detail ? (
          <span className={`min-w-0 truncate text-faint ${plainDetail ? "" : "font-mono text-[12px]"}`}>{detail}</span>
        ) : null}
        {status ? (
          <span className="shrink-0">
            <StatusIcon status={status} />
          </span>
        ) : null}
        {expandable ? (
          <ChevronRight className={`size-3.5 shrink-0 opacity-0 transition group-hover:opacity-100 ${open ? "rotate-90 opacity-100" : ""}`} />
        ) : null}
      </button>
      {open && children ? <div className="mt-1.5">{children}</div> : null}
    </li>
  );
}

const WRITES: Record<string, string> = { shopify_write: "Shopify", meta_write: "Meta ads" };

/** A change to Shopify or Meta reads by what happened to it: rejected by the merchant isn't a failure,
 *  and a call the platform refused (`{"ok": false}`) is. */
export function effectiveStatus(part: ToolPart): ToolStatus {
  if (!(part.name in WRITES)) return part.status;
  const out = part.output ?? "";
  if (/rejected this (change|action)/.test(out)) return "cancelled";
  if (part.status === "done" && /^\s*\{\s*"ok":\s*false/.test(out)) return "error";
  return part.status;
}

function writeError(output: string | null): string {
  try {
    const parsed = JSON.parse(output ?? "");
    return String(parsed?.error?.message ?? parsed?.error ?? output ?? "");
  } catch {
    return output ?? "";
  }
}

function WriteStep({ part }: { part: ToolPart }) {
  const where = WRITES[part.name];
  const status = effectiveStatus(part);
  const title = {
    running: `Changing ${where}`,
    awaiting_approval: "Waiting for your OK",
    awaiting_answer: "Waiting for you",
    done: `Changed ${where}`,
    cancelled: `Left ${where} as it was`,
    error: `Couldn't change ${where}`,
  }[status];
  const d = describeAction({ name: part.name, args: part.args });
  return (
    <Step icon={TOOLS[part.name]?.icon ?? Wrench} title={title} detail={d.title} status={status} plainDetail>
      {d.reason ? <p className="text-sm text-muted">{d.reason}</p> : null}
      {status === "error" ? <Pre label="What the platform said">{writeError(part.output)}</Pre> : null}
      <Pre label="Request">{d.technical}</Pre>
    </Step>
  );
}

function ToolStep({ part }: { part: ToolPart }) {
  if (part.name in WRITES) return <WriteStep part={part} />;
  const meta = TOOLS[part.name];
  return (
    <Step icon={meta?.icon ?? Wrench} title={toolTitle(part.name, part.status)} detail={meta?.detail?.(part.args)} status={part.status}>
      {toolDetails(part)}
    </Step>
  );
}

/** OpenAI streams its reasoning summary in parts, each starting with a bold title. Older transcripts
 *  have them glued together ("…here!**Analyzing attribution**"): start each title on its own line. */
const separateTitles = (text: string) => text.replace(/([^\n])(\*\*[^*\n]{2,100}\*\*\n)/g, "$1\n\n$2");

/** A one-line gist of the reasoning: its latest bold section title, else its first line. */
function reasoningGist(text: string): string {
  const titles = [...text.matchAll(/\*\*([^*\n]{2,100})\*\*/g)].map((m) => m[1].trim());
  const line = titles.length
    ? titles[titles.length - 1]
    : (text.split("\n").find((l) => l.trim()) ?? "").replace(/[*_`#>]/g, "").trim();
  return line.length > 90 ? `${line.slice(0, 90)}…` : line;
}

/** Reasoning, collapsed to one line by default (click to read it in full). */
function ReasoningStep({ text: raw, live }: { text: string; live: boolean }) {
  const text = separateTitles(raw);
  return (
    <Step
      icon={Brain}
      title={live ? <span className="shimmer">Reasoning</span> : "Reasoning"}
      detail={reasoningGist(text)}
      plainDetail
    >
      <div className="max-h-96 overflow-y-auto text-muted [&_.md_strong]:text-ink/70">
        <Markdown text={text} size="sm" />
      </div>
    </Step>
  );
}

function NoteStep({ text }: { text: string }) {
  return (
    <li className="relative pb-3 last:pb-0">
      <span className="absolute top-[8px] -left-[20px] size-2 rounded-full border-2 border-canvas bg-agent/60" />
      <div className="text-ink/80">
        <Markdown text={text} size="sm" />
      </div>
    </li>
  );
}

const DIRECTORS: Record<string, { name: string; icon: typeof Bot; phrase: string }> = {
  "image-director": { name: "Image director", icon: Palette, phrase: "worked with the image director" },
  "video-director": { name: "Video director", icon: Clapperboard, phrase: "worked with the video director" },
};

function HelperStep({ part, streaming }: { part: SubagentPart; streaming: boolean }) {
  const running = part.status === "running";
  const hasText = part.parts.some((p) => p.type === "text");
  const director = DIRECTORS[part.subagent_type];
  return (
    <Step
      icon={director?.icon ?? Bot}
      title={<span className="text-link">{director?.name ?? "Helper"}</span>}
      detail={part.description}
      status={part.status}
      defaultOpen={running}
      plainDetail
    >
      <div className="rounded-lg border border-agent/15 bg-wash/60 px-3 py-3">
        {part.parts.length ? <Timeline parts={part.parts} streaming={streaming && running} /> : null}
        {!hasText && part.output ? <Markdown text={part.output} size="sm" /> : null}
        {running && !part.parts.length ? <p className="text-sm text-faint">Starting…</p> : null}
      </div>
    </Step>
  );
}

/** The agent's steps, in order, on a thin vertical line. */
function Timeline({ parts, streaming }: { parts: Part[]; streaming: boolean }) {
  const last = parts.length - 1;
  return (
    <ol className="ml-3 border-l border-line pl-4">
      {parts.map((p, i) => {
        switch (p.type) {
          case "reasoning":
            return <ReasoningStep key={i} text={p.text} live={streaming && i === last} />;
          case "text":
            return <NoteStep key={i} text={p.text} />;
          case "tool":
            return p.name === "ask_question" ? null : <ToolStep key={p.id} part={p} />;
          case "subagent":
            return <HelperStep key={p.id} part={p} streaming={streaming} />;
          case "question":
            return <QuestionStep key={p.question_id} part={p} />;
          case "approval":
            return <ApprovalStep key={p.approval_id} part={p} />;
          default:
            return null;
        }
      })}
    </ol>
  );
}

function answerText(part: QuestionPart, i: number): string {
  const a = part.answers?.[i];
  if (a?.skipped) return "Skipped";
  return [...(a?.selected ?? []), ...(a?.other ? [`“${a.other}”`] : [])].join(", ") || "No answer";
}

function QuestionStep({ part }: { part: QuestionPart }) {
  const skipped = part.status === "skipped";
  const replied = part.status === "replied";
  const n = part.questions.length;
  const title = skipped
    ? `You skipped ${n === 1 ? "the question" : "the questions"}`
    : replied
      ? "You replied in the chat"
      : "You answered";
  return (
    <Step
      icon={MessageCircleQuestion}
      title={title}
      detail={
        skipped || replied ? undefined : part.questions.map((q, i) => `${q.header}: ${answerText(part, i)}`).join("; ")
      }
      plainDetail
    >
      <div className="space-y-3 rounded-[10px] border border-line bg-canvas px-3.5 py-3">
        {part.questions.map((q, i) => (
          <div key={i}>
            <p className="mb-0.5 text-[13px] leading-snug text-ink">{q.question}</p>
            <p className={`text-[12px] font-medium ${skipped || replied || part.answers?.[i]?.skipped ? "text-muted" : "text-ink"}`}>
              {skipped ? "Skipped" : replied ? "Answered in chat" : answerText(part, i)}
            </p>
          </div>
        ))}
      </div>
    </Step>
  );
}

function ApprovalStep({ part }: { part: ApprovalPart }) {
  const what = part.action_requests.map((a) => describeAction(a).title).join(", ");
  const verb = part.status === "approved" ? "You approved" : part.status === "rejected" ? "You rejected" : "You decided on";
  const detail = part.note ? `${what} · “${part.note}”` : what;
  return <Step icon={part.status === "rejected" ? Ban : Check} title={verb} detail={detail} plainDetail />;
}

const ACTION_PHRASES: Record<string, string> = {
  execute: "ran code",
  web_search: "searched the web",
  web_fetch: "read web pages",
  read_file: "read files",
  ls: "read files",
  glob: "read files",
  grep: "read files",
  write_file: "edited files",
  edit_file: "edited files",
  write_todos: "updated the plan",
  generate_image: "generated images",
  generate_video: "made a video",
  save_image_plan: "planned images",
  save_video_plan: "planned a video",
  get_video_plan: "read the video plan",
  render_video_plan: "rendered a video",
  view_video: "watched the video",
  render_image_plan: "rendered images",
  get_image_plan: "read the image plan",
  view_image: "looked at images",
  create_document: "wrote a document",
  update_document: "updated a document",
  read_document: "read a document",
  shopify_write: "changed Shopify",
  meta_write: "changed Meta ads",
};

/** "Ran code, searched the web, used 2 helpers" */
function summarize(parts: Part[]): string {
  const phrases: string[] = [];
  let helpers = 0;
  const directors: string[] = [];
  for (const p of parts) {
    const director = p.type === "subagent" ? DIRECTORS[p.subagent_type] : undefined;
    if (director) {
      if (!directors.includes(director.phrase)) directors.push(director.phrase);
    } else if (p.type === "subagent") helpers++;
    if (p.type === "tool" && p.name !== "ask_question") {
      const status = effectiveStatus(p);
      const phrase =
        p.name in WRITES && status !== "done"
          ? `proposed a ${WRITES[p.name]} change`
          : (ACTION_PHRASES[p.name] ?? `used ${humanize(p.name).toLowerCase()}`);
      if (!phrases.includes(phrase)) phrases.push(phrase);
    }
  }
  phrases.push(...directors);
  if (helpers) phrases.push(helpers === 1 ? "used a helper" : `used ${helpers} helpers`);
  if (parts.some((p) => p.type === "question")) phrases.push("asked you");
  if (parts.some((p) => p.type === "approval")) phrases.push("checked with you");
  if (!phrases.length) return "Reasoning";
  const shown = phrases.slice(0, 3).join(", ") + (phrases.length > 3 ? `, and ${phrases.length - 3} more` : "");
  return shown.charAt(0).toUpperCase() + shown.slice(1);
}

function currentActivity(parts: Part[]): string {
  for (let i = parts.length - 1; i >= 0; i--) {
    const p = parts[i];
    if (p.type === "subagent" && p.status === "running")
      return DIRECTORS[p.subagent_type] ? `Working with the ${DIRECTORS[p.subagent_type].name.toLowerCase()}` : "Working with helpers";
    if (p.type === "tool" && p.status === "running") return toolTitle(p.name, "running");
    if (p.type === "reasoning") return "Reasoning";
    if (p.type === "text") return "Working";
  }
  return "Working";
}

/** Everything the agent did for one reply: a single line that opens into the timeline. */
function AgentProcess({ parts, live, active }: { parts: Part[]; live: boolean; active: boolean }) {
  // One line by default, while working (the current step) and after (a summary), so the chat shows
  // the result and not the machinery. A click opens the full timeline.
  const [open, setOpen] = useState(false);
  const streaming = active;
  const failed = parts.filter(
    (p) => (p.type === "tool" && effectiveStatus(p) === "error") || (p.type === "subagent" && p.status === "error"),
  ).length;
  const steps = parts.filter((p) => p.type !== "text").length;
  return (
    <div className={`overflow-hidden rounded-xl border bg-canvas transition-colors ${streaming ? "border-agent/40" : "border-line"}`}>
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-label="Agent activity"
        className={`group flex h-10 w-full items-center gap-2.5 px-3 text-left text-[13.5px] transition-colors hover:bg-paper ${open ? "bg-paper" : ""}`}
      >
        <span className={`grid size-6 shrink-0 place-items-center rounded-md ${streaming ? "bg-wash text-agent" : "bg-stone text-muted"}`}>
          {streaming ? <Loader2 className="spin size-3.5" /> : <Workflow className="size-3.5" />}
        </span>
        {streaming ? (
          <span className="shimmer min-w-0 truncate font-medium">{currentActivity(parts)}…</span>
        ) : (
          <span className="min-w-0 truncate font-medium text-ink/85">{summarize(parts)}</span>
        )}
        <span className="ml-auto flex shrink-0 items-center gap-2 pl-2 text-[12px] text-faint">
          {!streaming && failed ? (
            <span className="rounded-md bg-danger-soft px-1.5 py-0.5 font-medium text-danger">{failed} failed</span>
          ) : null}
          {steps ? (
            <span className="hidden tabular-nums sm:inline">
              {steps} {steps === 1 ? "step" : "steps"}
            </span>
          ) : null}
          <ChevronRight className={`size-4 transition-transform ${open ? "rotate-90" : ""}`} />
        </span>
      </button>
      {open ? (
        <div className="border-t border-line px-3 pt-3.5 pb-3">
          <Timeline parts={parts} streaming={live} />
        </div>
      ) : null}
    </div>
  );
}

/** Waiting on the merchant (or an error): always shown outside the collapsible process. */
function needsYou(p: Part): boolean {
  return p.type === "error" || ((p.type === "question" || p.type === "approval") && p.status === "pending");
}

export function Parts({ parts, streaming = false }: { parts: Part[]; streaming?: boolean; nested?: boolean }) {
  // Everything the agent did, including questions it asked and decisions you made along the way, goes
  // into one process block in order; the text after its last step is the answer. Anything still waiting
  // on the merchant (and errors) stays visible below.
  // Assets never show inline: each one is a card that opens it in the asset panel.
  const visible = parts.filter((p) => !(p.type === "tool" && p.name === "ask_question") && p.type !== "asset");
  const flow = visible.filter((p) => !needsYou(p));
  const waiting = visible.filter(needsYou);
  let cut = flow.length;
  while (cut > 0 && flow[cut - 1].type === "text") cut--;
  const process = flow.slice(0, cut);
  const answer = flow.slice(cut);
  const answering = streaming && answer.length > 0;
  const assets = latestRefs(assetRefs(parts));

  return (
    <div className="space-y-3">
      {process.length ? <AgentProcess parts={process} live={streaming} active={streaming && !answering} /> : null}
      {answer.map((p, i) => (
        <div key={`a${i}`}>
          <Markdown text={(p as { text: string }).text} streaming={streaming && i === answer.length - 1} inlineImages={false} />
        </div>
      ))}
      {assets.length ? (
        <div className="flex flex-col gap-2 py-1">
          {assets.map((a) => (
            <AssetCard key={a.id} asset={a} />
          ))}
        </div>
      ) : null}
      {waiting.map((p, i) => {
        switch (p.type) {
          case "question":
            return <AskedQuestions key={p.question_id} part={p} />;
          case "approval":
            return (
              <p
                key={p.approval_id}
                className={`flex items-center gap-1.5 py-1 text-sm ${
                  p.status === "approved" ? "text-success" : p.status === "rejected" ? "text-muted" : "text-warn"
                }`}
              >
                {p.status === "approved" ? <Check className="size-4" /> : p.status === "rejected" ? <Ban className="size-4" /> : <Clock className="size-4" />}
                {p.status === "approved"
                  ? "You approved this"
                  : p.status === "rejected"
                    ? "You rejected this"
                    : `Waiting for your OK below: ${p.action_requests.map((a) => describeAction(a).title).join(", ")}`}
              </p>
            );
          case "error":
            return (
              <p key={`e${i}`} className="flex items-start gap-2 rounded-[10px] border border-danger/25 bg-danger-soft px-3.5 py-2.5 text-sm text-danger">
                <CircleAlert className="mt-0.5 size-4 shrink-0" /> {p.message}
              </p>
            );
          default:
            return null;
        }
      })}
    </div>
  );
}

type QuestionPart = Extract<Part, { type: "question" }>;
type ApprovalPart = Extract<Part, { type: "approval" }>;

function AskedQuestions({ part }: { part: QuestionPart }) {
  if (part.status === "pending") {
    return (
      <p className="flex items-center gap-1.5 py-1 text-sm text-link">
        <MessageCircleQuestion className="size-4" />
        Asked you {part.questions.length === 1 ? "a question" : `${part.questions.length} questions`}
      </p>
    );
  }
  if (part.status === "skipped") {
    return (
      <p className="flex items-center gap-1.5 py-1 text-sm text-muted">
        <MessageCircleQuestion className="size-4" /> You skipped {part.questions.length === 1 ? "the question" : "the questions"}
      </p>
    );
  }
  return (
    <div className="my-1 rounded-xl border border-line bg-paper px-3.5 py-2.5">
      <dl className="space-y-1.5 text-sm">
        {part.questions.map((q, i) => {
          const a = part.answers?.[i];
          const text = [...(a?.selected ?? []), ...(a?.other ? [`“${a.other}”`] : [])].join(", ");
          return (
            <div key={i}>
              <dt className="text-muted">{q.question}</dt>
              <dd>{text || "No answer"}</dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}
