import { BookOpen, Bot, Check, ChevronRight, CircleAlert, Globe, Loader2, Megaphone, Store, Terminal, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import type { Part, Todo } from "../../lib/api";
import type { SessionUsage } from "../../lib/session";

type Subagent = Extract<Part, { type: "subagent" }>;

export function collectSubagents(parts: Part[]): Subagent[] {
  return parts.flatMap((p) => (p.type === "subagent" ? [p, ...collectSubagents(p.parts)] : []));
}

const VISIBLE_DONE = 1; // finished steps kept in view above the current one

function StepIcon({ status }: { status: Todo["status"] }) {
  if (status === "completed")
    return (
      <span className="grid size-[18px] place-items-center rounded-full bg-muted text-canvas">
        <Check className="size-3" strokeWidth={3} />
      </span>
    );
  if (status === "in_progress") return <Loader2 className="spin size-[18px] text-agent" />;
  return <span className="size-[15px] rounded-full border-[1.5px] border-faint" />;
}

/** The plan as a vertical line of steps; older finished steps fold into "N earlier steps". */
function Steps({ todos }: { todos: Todo[] }) {
  const [expanded, setExpanded] = useState(false);
  const firstOpen = todos.findIndex((t) => t.status !== "completed");
  const anchor = firstOpen < 0 ? todos.length - 1 : firstOpen;
  const hidden = expanded ? 0 : Math.max(0, anchor - VISIBLE_DONE);
  const shown = todos.slice(hidden < 2 ? 0 : hidden);
  return (
    <ol className="relative">
      {hidden >= 2 ? (
        <li className="relative flex gap-3 pb-4">
          <span className="absolute top-0 -bottom-0 left-[9px] w-px border-l border-dashed border-line" aria-hidden />
          <span className="w-[18px] shrink-0" />
          <button type="button" onClick={() => setExpanded(true)} className="text-sm text-faint hover:text-ink">
            {hidden} earlier steps
          </button>
        </li>
      ) : null}
      {shown.map((t, i) => (
        <li key={i} className="relative flex gap-3 pb-4 last:pb-0">
          {i < shown.length - 1 ? <span className="absolute top-5 -bottom-1 left-[9px] w-px bg-line" aria-hidden /> : null}
          <span className="relative z-10 mt-[1px] grid size-[18px] shrink-0 place-items-center bg-canvas">
            <StepIcon status={t.status} />
          </span>
          <span
            className={`text-sm leading-5 ${
              t.status === "completed" ? "text-muted" : t.status === "in_progress" ? "font-medium text-ink" : "text-ink/80"
            }`}
          >
            {t.content}
          </span>
        </li>
      ))}
    </ol>
  );
}

function Favicon({ domain }: { domain: string }) {
  const [failed, setFailed] = useState(false);
  return failed ? (
    <span className="grid size-[18px] place-items-center rounded-full bg-stone ring-2 ring-canvas">
      <Globe className="size-3 text-faint" />
    </span>
  ) : (
    <img
      src={`https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=64`}
      alt=""
      onError={() => setFailed(true)}
      className="size-[18px] rounded-full bg-canvas object-cover ring-2 ring-canvas"
    />
  );
}

/** One "Used in this session" row: icon, name, a short detail on the right; opens if it has more. */
function UsedRow({ icon: Icon, label, detail, children }: { icon: typeof Globe; label: string; detail?: ReactNode; children?: ReactNode }) {
  const [open, setOpen] = useState(false);
  const expandable = !!children;
  return (
    <li>
      <button
        type="button"
        disabled={!expandable}
        onClick={() => setOpen((o) => !o)}
        aria-expanded={expandable ? open : undefined}
        className="group flex w-full items-center gap-3 rounded-lg py-1.5 text-left enabled:hover:text-ink"
      >
        <Icon className="size-[18px] shrink-0 text-muted" />
        <span className="shrink-0 text-sm text-ink/90">{label}</span>
        <span className="ml-auto flex min-w-0 items-center justify-end gap-1.5 text-sm text-faint">
          {typeof detail === "string" ? <span className="truncate">{detail}</span> : detail}
        </span>
        {expandable ? (
          <ChevronRight className={`size-3.5 shrink-0 text-faint transition-transform ${open ? "rotate-90" : ""}`} />
        ) : null}
      </button>
      {open && children ? <div className="mt-1 mb-2 ml-[30px]">{children}</div> : null}
    </li>
  );
}

function domainsOf(usage: SessionUsage): string[] {
  return [...new Set(usage.sources.map((s) => s.domain))];
}

/** Right-hand panel: the current plan, then what the agent has used in this chat. Rendered only when
 *  there's something to show. */
const DIRECTOR_NAMES: Record<string, string> = { "image-director": "Image director", "video-director": "Video director" };

export default function PlanPanel({
  todos,
  usage,
  shopDomain,
  adAccount,
  onClose,
}: {
  todos: Todo[] | null;
  usage: SessionUsage;
  shopDomain?: string;
  adAccount?: string;
  onClose: () => void;
}) {
  const domains = domainsOf(usage);
  const runningHelpers = usage.helpers.filter((h) => h.status === "running").length;
  const used =
    usage.shopify || usage.meta || domains.length || usage.skills.length || usage.codeRuns || usage.helpers.length;
  return (
    <aside className="flex max-h-full min-h-0 w-full flex-col overflow-hidden rounded-2xl border border-hairline bg-canvas shadow-[0_16px_48px_rgba(23,23,28,0.14)]">
      <div className="flex items-center justify-between px-5 pt-4 pb-3">
        <h2 className="text-[15px] font-medium">Progress</h2>
        <button onClick={onClose} className="-mr-1.5 rounded-md p-1 text-muted hover:bg-stone hover:text-ink" aria-label="Hide progress">
          <X className="size-4" />
        </button>
      </div>
      <div className="min-h-0 overflow-y-auto px-5 pb-4">
        {todos?.length ? <Steps todos={todos} /> : null}

        {used ? (
          <section className={todos?.length ? "mt-4 border-t border-hairline pt-4" : ""}>
            <h3 className="mb-1.5 text-[15px] font-medium">Used in this session</h3>
            <ul>
              {usage.shopify ? <UsedRow icon={Store} label="Shopify" detail={shopDomain} /> : null}
              {usage.meta ? <UsedRow icon={Megaphone} label="Meta ads" detail={adAccount} /> : null}
              {domains.length ? (
                <UsedRow
                  icon={Globe}
                  label="Web search"
                  detail={
                    <>
                      <span className="flex -space-x-1">
                        {domains.slice(0, 3).map((d) => (
                          <Favicon key={d} domain={d} />
                        ))}
                      </span>
                      {domains.length > 3 ? <span className="tabular-nums">+{domains.length - 3}</span> : null}
                    </>
                  }
                >
                  <ul className="max-h-56 space-y-1 overflow-y-auto">
                    {usage.sources.map((s) => (
                      <li key={s.url}>
                        <a href={s.url} target="_blank" rel="noreferrer" className="flex min-w-0 items-center gap-2 text-sm text-muted hover:text-ink">
                          <Favicon domain={s.domain} />
                          <span className="truncate">{s.url.replace(/^https?:\/\/(www\.)?/, "")}</span>
                        </a>
                      </li>
                    ))}
                  </ul>
                </UsedRow>
              ) : null}
              {usage.skills.length ? (
                <UsedRow icon={BookOpen} label="Skills" detail={usage.skills.join(", ")}>
                  <ul className="space-y-0.5 text-sm text-muted">
                    {usage.skills.map((s) => (
                      <li key={s}>{s}</li>
                    ))}
                  </ul>
                </UsedRow>
              ) : null}
              {usage.codeRuns ? (
                <UsedRow
                  icon={Terminal}
                  label="Code sandbox"
                  detail={`${usage.codeRuns} ${usage.codeRuns === 1 ? "run" : "runs"}`}
                />
              ) : null}
              {usage.helpers.length ? (
                <UsedRow
                  icon={Bot}
                  label="Helpers"
                  detail={
                    <>
                      {runningHelpers ? <Loader2 className="spin size-3.5 text-agent" /> : null}
                      <span className="tabular-nums">{runningHelpers ? `${runningHelpers} working` : usage.helpers.length}</span>
                    </>
                  }
                >
                  <ul className="space-y-1.5">
                    {usage.helpers.map((s) => (
                      <li key={s.id} className="flex items-start gap-2 text-sm">
                        {s.status === "running" ? (
                          <Loader2 className="spin mt-0.5 size-3.5 shrink-0 text-agent" />
                        ) : s.status === "error" ? (
                          <CircleAlert className="mt-0.5 size-3.5 shrink-0 text-danger" />
                        ) : (
                          <Check className="mt-0.5 size-3.5 shrink-0 text-muted" />
                        )}
                        <span className={`line-clamp-2 ${s.status === "running" ? "text-ink" : "text-muted"}`}>
                          {DIRECTOR_NAMES[s.subagent_type] ? <span className="font-medium">{DIRECTOR_NAMES[s.subagent_type]}: </span> : null}
                          {s.description}
                        </span>
                      </li>
                    ))}
                  </ul>
                </UsedRow>
              ) : null}
            </ul>
          </section>
        ) : null}
      </div>
    </aside>
  );
}
