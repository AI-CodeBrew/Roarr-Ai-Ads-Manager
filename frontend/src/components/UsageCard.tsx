import { useEffect, useRef, useState } from "react";
import type { WorkspaceUsage } from "../lib/api";
import { formatCredits, formatTokens, usdToCredits } from "../lib/format";

export interface ChatStats {
  costUsd: number;
  inputTokens: number;
  outputTokens: number;
  modelCalls: number;
  contextTokens: number;
  contextWindow: number | null;
  live: boolean;
}

const contextPct = (chat: ChatStats | null) =>
  chat?.contextWindow ? Math.min(100, (chat.contextTokens / chat.contextWindow) * 100) : 0;

/** Credits and context for the open chat, plus the workspace's recent total. */
export function UsageCard({ chat, workspace }: { chat: ChatStats | null; workspace: WorkspaceUsage | null }) {
  const pct = contextPct(chat);
  const bar = pct > 85 ? "bg-danger" : pct > 60 ? "bg-warn" : "bg-agent";
  const chatCredits = chat ? usdToCredits(chat.costUsd) : 0;
  return (
    <div className="w-72 rounded-xl border border-line bg-canvas px-4 py-3.5 text-sm shadow-pop">
      {chat ? (
        <>
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[11px] font-medium tracking-[0.08em] text-faint uppercase">This chat</span>
            {chat.live ? <span className="size-1.5 animate-pulse rounded-full bg-accent" title="Updating live" /> : null}
          </div>
          <dl className="space-y-1.5">
            <div
              className="flex justify-between gap-3"
              title={`${chat.inputTokens.toLocaleString()} input and ${chat.outputTokens.toLocaleString()} output tokens across ${chat.modelCalls} model calls.`}
            >
              <dt className="text-muted">Credits</dt>
              <dd className="font-medium tabular-nums">{formatCredits(chatCredits)}</dd>
            </div>
            <div className="flex justify-between gap-3" title="Size of the conversation the agent carries into its next step">
              <dt className="text-muted">Context</dt>
              <dd className="tabular-nums">
                {formatTokens(chat.contextTokens)}
                {chat.contextWindow ? <span className="text-faint"> / {formatTokens(chat.contextWindow)}</span> : null}
              </dd>
            </div>
          </dl>
          <div
            className="mt-2 h-1 overflow-hidden rounded-full bg-stone"
            role="progressbar"
            aria-label="Context window used"
            aria-valuenow={Math.round(pct)}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div className={`h-full rounded-full transition-[width] duration-500 ${bar}`} style={{ width: `${Math.max(pct, chat.contextTokens ? 1 : 0)}%` }} />
          </div>
          <p className="mt-1 text-xs text-faint">{pct < 1 && chat.contextTokens ? "<1" : Math.round(pct)}% of the context window</p>
        </>
      ) : null}
      {workspace ? (
        <p className={`text-xs text-faint ${chat ? "mt-3 border-t border-hairline pt-3" : ""}`}>
          Credits left: <span className="text-muted tabular-nums">{formatCredits(workspace.credits_remaining)}</span>
          {" · "}
          last 30 days: <span className="text-muted tabular-nums">{formatCredits(workspace.credits_used_30d)}</span>
        </p>
      ) : null}
    </div>
  );
}

/** A small ring showing how full the context window is. */
function ContextRing({ pct }: { pct: number }) {
  const r = 5.5;
  const c = 2 * Math.PI * r;
  const tone = pct > 85 ? "text-danger" : pct > 60 ? "text-warn" : "text-agent";
  return (
    <svg viewBox="0 0 14 14" className="size-3.5 shrink-0 -rotate-90" aria-hidden>
      <circle cx="7" cy="7" r={r} fill="none" strokeWidth="2" className="stroke-line" />
      <circle
        cx="7"
        cy="7"
        r={r}
        fill="none"
        strokeWidth="2"
        strokeLinecap="round"
        stroke="currentColor"
        className={`${tone} transition-[stroke-dasharray] duration-500`}
        strokeDasharray={`${Math.max(pct > 0 ? 1.5 : 0, (pct / 100) * c)} ${c}`}
      />
    </svg>
  );
}

/** In the chat header: credits and context at a glance; click for the details. */
export default function UsagePill({ chat, workspace }: { chat: ChatStats; workspace: WorkspaceUsage | null }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  const pct = contextPct(chat);
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        title="Credits and context for this chat"
        className={`flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[12.5px] font-medium transition-colors ${open ? "border-agent/50 bg-wash" : "border-line bg-canvas hover:bg-hover"}`}
      >
        <ContextRing pct={pct} />
        <span className="tabular-nums">{formatCredits(usdToCredits(chat.costUsd))}</span>
        <span className="hidden text-faint sm:inline">cr</span>
        <span className="hidden text-faint sm:inline">·</span>
        <span className="hidden font-normal text-muted tabular-nums sm:inline">{formatTokens(chat.contextTokens)}</span>
        {chat.live ? <span className="size-1.5 animate-pulse rounded-full bg-accent" aria-label="Updating live" /> : null}
      </button>
      {open ? (
        <div className="rise-in absolute top-full right-0 z-30 mt-2">
          <UsageCard chat={chat} workspace={workspace} />
        </div>
      ) : null}
    </div>
  );
}
