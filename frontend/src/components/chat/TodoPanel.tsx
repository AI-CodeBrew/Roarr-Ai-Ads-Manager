import { CheckCircle2, ChevronDown, Circle, LoaderCircle } from "lucide-react";
import { useState } from "react";
import type { Todo } from "../../lib/api";

export function TodoList({ todos }: { todos: Todo[] }) {
  return (
    <ul className="space-y-1.5">
      {todos.map((t, i) => (
        <li key={i} className="flex items-start gap-2 text-sm">
          {t.status === "completed" ? (
            <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" />
          ) : t.status === "in_progress" ? (
            <LoaderCircle className="spin mt-0.5 size-4 shrink-0 text-agent" />
          ) : (
            <Circle className="mt-0.5 size-4 shrink-0 text-faint" />
          )}
          <span className={t.status === "completed" ? "text-muted line-through decoration-faint/60" : t.status === "in_progress" ? "text-ink" : "text-ink/80"}>
            {t.content}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** The agent's current plan, pinned above the message box. */
export default function TodoPanel({ todos, live }: { todos: Todo[]; live: boolean }) {
  const done = todos.filter((t) => t.status === "completed").length;
  const allDone = done === todos.length;
  const [open, setOpen] = useState(!allDone || live);
  const current = todos.find((t) => t.status === "in_progress");
  return (
    <div className="mb-2 rounded-lg border border-hairline bg-canvas">
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open} className="flex w-full items-center gap-2 px-3.5 py-2.5 text-left text-sm">
        <span>{allDone ? "Plan complete" : "Plan"}</span>
        <span className="text-faint">{done} of {todos.length} done</span>
        {!open && current ? <span className="truncate text-muted">{current.content}</span> : null}
        <ChevronDown className={`ml-auto size-4 shrink-0 text-faint transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open ? <div className="max-h-48 overflow-y-auto px-3.5 pb-3"><TodoList todos={todos} /></div> : null}
    </div>
  );
}
