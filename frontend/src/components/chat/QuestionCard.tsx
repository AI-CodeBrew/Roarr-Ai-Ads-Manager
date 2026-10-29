import { Check, ChevronLeft, ChevronRight, Loader2, Pencil, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Approval, type QuestionAnswer, type Run } from "../../lib/api";

type Draft = { selected: string[]; other: string; skipped: boolean };
type Saved = { index: number; drafts: Draft[] };

const blank = (): Draft => ({ selected: [], other: "", skipped: false });
const isAnswered = (d: Draft) => d.skipped || d.selected.length > 0 || d.other.trim().length > 0;

function readSaved(key: string, count: number): Saved {
  try {
    const raw = JSON.parse(window.sessionStorage.getItem(key) || "null") as Saved | null;
    if (raw && Array.isArray(raw.drafts) && raw.drafts.length === count) {
      return { index: Math.min(Math.max(0, raw.index | 0), count - 1), drafts: raw.drafts.map((d) => ({ ...blank(), ...d })) };
    }
  } catch {
    // Storage can be unavailable (private windows); the card still works without it.
  }
  return { index: 0, drafts: Array.from({ length: count }, blank) };
}

/**
 * The agent's questions, docked above the composer while the run waits.
 *
 * One question at a time with a pager, numbered options (1-9 on the keyboard), a free-text row for
 * anything the agent didn't offer, and Skip. Picking a single-choice option answers it and moves on;
 * answering the last question sends everything. Closing the card lets the merchant reply in the chat
 * instead, and that message becomes the answer.
 */
export default function QuestionCard({
  pending,
  onResumed,
  onDismiss,
}: {
  pending: Approval;
  onResumed: (run: Run | null) => void;
  onDismiss: () => void;
}) {
  const questions = pending.questions;
  const storageKey = `kluck.questions:${pending.id}`;
  const [{ index, drafts }, setState] = useState<Saved>(() => readSaved(storageKey, questions.length));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  const q = questions[index];
  const draft = drafts[index];
  const multi = !!q?.multi_select;
  const last = index >= questions.length - 1;
  const [typed, setTyped] = useState(draft?.other ?? "");

  useEffect(() => {
    try {
      window.sessionStorage.setItem(storageKey, JSON.stringify({ index, drafts }));
    } catch {
      // ignore
    }
  }, [storageKey, index, drafts]);

  useEffect(() => {
    setTyped(drafts[index]?.other ?? "");
    setError("");
    // Only when the visible question changes, not on every keystroke.
  }, [index]);

  const send = useCallback(
    async (all: Draft[]) => {
      setBusy(true);
      setError("");
      try {
        const answers = all.map<QuestionAnswer>((d) =>
          d.skipped ? { selected: [], other: null, skipped: true } : { selected: d.selected, other: d.other.trim() || null },
        );
        const res = await api<{ run: Run | null }>(`/questions/${pending.id}/answer`, { method: "POST", json: { answers } });
        try {
          window.sessionStorage.removeItem(storageKey);
        } catch {
          // ignore
        }
        onResumed(res.run);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Couldn't send your answer");
        setBusy(false);
      }
    },
    [onResumed, pending.id, storageKey],
  );

  /** Store this question's answer, then go to the next unanswered one, or send if all are done. */
  const commit = useCallback(
    (next: Draft) => {
      const all = drafts.map((d, i) => (i === index ? next : d));
      const nextOpen = all.findIndex((d, i) => i > index && !isAnswered(d));
      const firstOpen = all.findIndex((d) => !isAnswered(d));
      setState({ index: nextOpen >= 0 ? nextOpen : firstOpen >= 0 ? firstOpen : index, drafts: all });
      if (firstOpen < 0) void send(all);
    },
    [drafts, index, send],
  );

  const pick = useCallback(
    (label: string) => {
      if (busy || !q) return;
      if (multi) {
        const has = draft.selected.includes(label);
        const selected = has ? draft.selected.filter((l) => l !== label) : [...draft.selected, label];
        setState({ index, drafts: drafts.map((d, i) => (i === index ? { ...d, selected, skipped: false } : d)) });
        return;
      }
      commit({ selected: [label], other: "", skipped: false });
    },
    [busy, q, multi, draft, index, drafts, commit],
  );

  const skip = useCallback(() => {
    if (busy) return;
    commit({ selected: [], other: "", skipped: true });
  }, [busy, commit]);

  const submitTyped = () => {
    const text = typed.trim();
    if (!text || busy) return;
    commit({ selected: multi ? draft.selected : [], other: text, skipped: false });
  };

  // 1-9 picks an option and Escape closes the card, unless the merchant is typing somewhere.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (busy || e.metaKey || e.ctrlKey || e.altKey) return;
      const el = document.activeElement as HTMLElement | null;
      if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable)) {
        if (e.key === "Escape" && el === inputRef.current) inputRef.current?.blur();
        return;
      }
      if (e.key === "Escape") {
        onDismiss();
        return;
      }
      const n = Number(e.key);
      if (q && Number.isInteger(n) && n >= 1 && n <= q.options.length) {
        e.preventDefault();
        pick(q.options[n - 1].label);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, q, pick, onDismiss]);

  if (!q) return null;
  const go = (to: number) => setState({ index: Math.min(Math.max(0, to), questions.length - 1), drafts });

  return (
    <div className="panel-in mb-2 w-full overflow-hidden rounded-2xl border border-hairline bg-canvas shadow-[0_8px_28px_-14px_rgba(23,23,28,0.35)]">
      <div className="flex items-start gap-3 px-4 pt-3.5 pb-2.5">
        <p className="min-w-0 flex-1 text-[14px] leading-snug text-ink">{q.question}</p>
        {questions.length > 1 ? (
          <div className="flex shrink-0 items-center gap-1 pt-0.5">
            <button
              type="button"
              disabled={index === 0 || busy}
              onClick={() => go(index - 1)}
              className="rounded p-0.5 text-faint transition-colors hover:text-ink disabled:opacity-30"
              aria-label="Previous question"
            >
              <ChevronLeft className="size-3.5" />
            </button>
            <span className="font-mono text-[11px] text-faint tabular-nums">
              Question {index + 1} of {questions.length}
            </span>
            <button
              type="button"
              disabled={last || busy}
              onClick={() => go(index + 1)}
              className="rounded p-0.5 text-faint transition-colors hover:text-ink disabled:opacity-30"
              aria-label="Next question"
            >
              <ChevronRight className="size-3.5" />
            </button>
          </div>
        ) : null}
        <button
          type="button"
          onClick={onDismiss}
          title="Close and reply in the chat instead"
          className="shrink-0 rounded p-0.5 text-faint transition-colors hover:text-ink"
          aria-label="Close questions"
        >
          <X className="size-4" />
        </button>
      </div>

      <div role={multi ? "group" : "radiogroup"} aria-label={q.header} className="px-1.5 pb-1">
        {q.options.map((o, i) => {
          const on = draft.selected.includes(o.label);
          return (
            <button
              key={o.label}
              type="button"
              role={multi ? "checkbox" : "radio"}
              aria-checked={on}
              disabled={busy}
              onClick={() => pick(o.label)}
              className={`group flex w-full items-center gap-3 rounded-xl px-2.5 py-2.5 text-left transition-colors hover:bg-hover disabled:cursor-not-allowed disabled:opacity-50 ${
                on ? "bg-hover" : ""
              }`}
            >
              <span
                className={`flex size-5 shrink-0 items-center justify-center border font-mono text-[11px] tabular-nums transition-colors ${
                  multi ? "rounded-[4px]" : "rounded-md"
                } ${
                  on
                    ? "border-near bg-near text-white"
                    : "border-hairline bg-stone/60 text-faint group-hover:border-near group-hover:bg-near group-hover:text-white"
                }`}
              >
                {on ? <Check className="size-3" strokeWidth={3} /> : i + 1}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[13.5px] leading-snug text-ink">{o.label}</span>
                {o.description ? (
                  <span className="mt-0.5 block text-[12px] leading-snug text-muted">{o.description}</span>
                ) : null}
              </span>
            </button>
          );
        })}
      </div>

      {error ? <p className="px-4 pb-1.5 text-[12px] text-danger">{error}</p> : null}

      <div className="flex items-center gap-2.5 border-t border-hairline px-4 py-2.5">
        <Pencil className="size-3.5 shrink-0 text-faint" />
        <input
          ref={inputRef}
          value={typed}
          disabled={busy}
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && typed.trim()) {
              e.preventDefault();
              submitTyped();
            }
          }}
          placeholder={multi ? "Add something else" : "Type any answer"}
          className="min-w-0 flex-1 bg-transparent text-[13.5px] text-ink outline-none placeholder:text-faint disabled:opacity-50"
        />
        {multi && !typed.trim() ? (
          <span className="shrink-0 text-[12px] text-faint tabular-nums">{draft.selected.length} selected</span>
        ) : null}
        {typed.trim() || (multi && draft.selected.length) ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => (typed.trim() ? submitTyped() : commit({ ...draft, skipped: false }))}
            className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-lg bg-near px-3 text-[12px] font-medium text-white transition-colors hover:bg-ink disabled:opacity-50"
          >
            {busy ? <Loader2 className="size-3 animate-spin" /> : null}
            {drafts.every((d, i) => i === index || isAnswered(d)) ? "Send" : "Next"}
          </button>
        ) : (
          <button
            type="button"
            disabled={busy}
            onClick={skip}
            className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-lg border border-hairline px-3 text-[12px] text-muted transition-colors hover:bg-hover hover:text-ink disabled:opacity-50"
          >
            {busy ? <Loader2 className="size-3 animate-spin" /> : null}
            Skip
          </button>
        )}
      </div>
    </div>
  );
}
