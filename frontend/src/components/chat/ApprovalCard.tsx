import { ArrowRight, ChevronDown, ChevronRight, Loader2, Megaphone, ShieldCheck, Store, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { api, type Approval, type Run } from "../../lib/api";
import { describeAction, type ChangeRow, type Described } from "../../lib/approvals";

const PLATFORM = {
  shopify: { label: "Shopify", icon: Store },
  meta: { label: "Meta ads", icon: Megaphone },
  other: { label: "Action", icon: ShieldCheck },
} as const;

/** A paused change waiting for the merchant. Nothing runs until they decide. Docked above the
 *  composer like the question card: what changes in plain words, then Approve or Reject. */
export default function ApprovalCard({
  approval,
  onResumed,
  canDecide = true,
}: {
  approval: Approval;
  onResumed: (run: Run | null) => void;
  /** false for members whose access doesn't include approving changes: they see the card, not the buttons. */
  canDecide?: boolean;
}) {
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  const allowed = (name: string) =>
    approval.review_configs.find((c) => c.action_name === name)?.allowed_decisions ?? ["approve", "reject"];
  const canReject = approval.action_requests.every((a) => allowed(a.name).includes("reject"));
  const items = approval.action_requests.map(describeAction);
  const many = items.length > 1;
  const platforms = [...new Set(items.map((d) => d.platform))];
  const head = platforms.length === 1 ? PLATFORM[platforms[0]] : PLATFORM.other;

  async function decide(type: "approve" | "reject") {
    setBusy(type);
    setError("");
    try {
      const decisions = approval.action_requests.map(() =>
        type === "approve" ? { type } : { type, ...(note.trim() ? { note: note.trim() } : {}) },
      );
      const res = await api<{ run: Run | null }>(`/approvals/${approval.id}/decide`, { method: "POST", json: { decisions } });
      onResumed(res.run);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't send your decision");
      setBusy(null);
    }
  }

  return (
    <div className="panel-in mb-2 w-full overflow-hidden rounded-2xl border border-warn/35 bg-canvas shadow-pop">
      <div className="flex items-center gap-2 px-4 pt-3 text-[12px] font-medium text-muted">
        <head.icon className="size-3.5" />
        <span>{head.label}</span>
        <span className="ml-auto inline-flex items-center gap-1.5 rounded-full bg-warn-soft px-2 py-0.5 text-[11.5px] font-medium text-warn">
          <span className="size-1.5 rounded-full bg-warn" />
          Needs your OK
        </span>
      </div>

      <div className="max-h-[46vh] overflow-y-auto">
        {many ? (
          <p className="px-4 pt-2 text-[15px] leading-snug font-medium text-ink">FynkTech wants to make {items.length} changes</p>
        ) : null}
        {items.map((d, i) => (
          <Action key={i} d={d} index={many ? i + 1 : null} />
        ))}
      </div>

      {error ? <p className="px-4 pb-1.5 text-[12.5px] text-danger">{error}</p> : null}

      {!canDecide ? (
        <p className="border-t border-line bg-paper px-4 py-3 text-[12.5px] text-muted">
          Waiting for someone with access to approve changes. Your access doesn't include it.
        </p>
      ) : rejecting ? (
        <div className="border-t border-hairline px-4 py-3">
          <label className="block text-[12.5px] text-muted" htmlFor={`reject-${approval.id}`}>
            Tell FynkTech why, so it can suggest something better (optional)
          </label>
          <textarea
            id={`reject-${approval.id}`}
            autoFocus
            rows={2}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="e.g. Wait until Eid, or keep the budget under Rs 4,000"
            className="mt-1.5 block w-full resize-none rounded-lg border border-hairline bg-surface px-3 py-2 text-[13.5px] outline-none placeholder:text-faint focus:border-focus focus:ring-4 focus:ring-focus/15"
          />
          <div className="mt-2 flex items-center justify-end gap-2">
            <button
              onClick={() => setRejecting(false)}
              disabled={!!busy}
              className="h-8 rounded-lg px-3 text-[13px] text-muted hover:bg-stone hover:text-ink disabled:opacity-50"
            >
              Back
            </button>
            <button
              onClick={() => decide("reject")}
              disabled={!!busy}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-danger/40 px-3 text-[13px] font-medium text-danger hover:bg-danger-soft disabled:opacity-50"
            >
              {busy === "reject" ? <Loader2 className="size-3.5 animate-spin" /> : null}
              Don't make {many ? "these changes" : "this change"}
            </button>
          </div>
        </div>
      ) : (
        <div className="flex items-center gap-2 border-t border-line bg-paper px-4 py-2.5">
          <p className="min-w-0 flex-1 text-[12.5px] text-faint">Nothing changes until you approve.</p>
          {canReject ? (
            <button
              onClick={() => setRejecting(true)}
              disabled={!!busy}
              className="h-9 shrink-0 rounded-[10px] border border-line bg-canvas px-3.5 text-[13px] font-medium text-ink hover:bg-hover disabled:opacity-50"
            >
              Reject
            </button>
          ) : null}
          <button
            onClick={() => decide("approve")}
            disabled={!!busy}
            className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-[10px] bg-near px-4 text-[13px] font-medium text-white hover:bg-near-hover disabled:opacity-50"
          >
            {busy === "approve" ? <Loader2 className="size-3.5 animate-spin" /> : null}
            {many ? `Approve all ${items.length}` : "Approve"}
          </button>
        </div>
      )}
    </div>
  );
}

function Action({ d, index }: { d: Described; index: number | null }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`px-4 pt-2 pb-3 ${index && index > 1 ? "border-t border-hairline/70" : ""}`}>
      <p className={`${index ? "text-[14px]" : "text-[16px]"} leading-snug font-medium text-ink`}>
        {index ? <span className="mr-1.5 font-mono text-[12px] text-faint tabular-nums">{index}.</span> : null}
        {d.title}
      </p>
      {d.reason ? <p className="mt-1 text-[13.5px] leading-snug text-muted">{d.reason}</p> : null}
      {d.changes.length ? (
        <ul className="mt-2.5 divide-y divide-hairline/70 rounded-xl border border-line bg-paper">
          {d.changes.map((c, i) => (
            <Change key={i} c={c} showItem={i === 0 || c.item !== d.changes[i - 1].item} />
          ))}
        </ul>
      ) : null}
      {d.impact ? (
        <p className="mt-2 flex items-start gap-1.5 rounded-lg bg-warn-soft px-2.5 py-1.5 text-[12.5px] leading-snug text-ink">
          <TriangleAlert className="mt-px size-3.5 shrink-0 text-warn" />
          {d.impact}
        </p>
      ) : null}
      <button
        onClick={() => setOpen((v) => !v)}
        className="mt-2 inline-flex items-center gap-1 text-[12px] text-faint hover:text-ink"
        aria-expanded={open}
      >
        {open ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
        Technical details
      </button>
      {open ? (
        <pre className="mt-1.5 max-h-48 overflow-auto rounded-lg border border-hairline bg-stone/60 px-2.5 py-2 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap text-muted">
          {d.technical}
        </pre>
      ) : null}
    </div>
  );
}

function Change({ c, showItem }: { c: ChangeRow; showItem: boolean }) {
  return (
    <li className="px-3 py-2">
      {showItem && c.item ? <p className="text-[12px] text-muted">{c.item}</p> : null}
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <span className="min-w-[88px] text-[13px] text-ink">{c.field || "Change"}</span>
        <span className="ml-auto flex min-w-0 flex-wrap items-baseline justify-end gap-x-1.5 text-[13.5px]">
          {c.before ? (
            <>
              <span className="text-faint line-through decoration-faint/60">{c.before}</span>
              <ArrowRight className="size-3 shrink-0 self-center text-faint" />
            </>
          ) : c.isNew ? (
            <span className="rounded bg-wash-green px-1.5 text-[11px] leading-[18px] text-green">New</span>
          ) : (
            <ArrowRight className="size-3 shrink-0 self-center text-faint" />
          )}
          <span className="font-medium text-ink">{c.after}</span>
        </span>
      </div>
    </li>
  );
}
