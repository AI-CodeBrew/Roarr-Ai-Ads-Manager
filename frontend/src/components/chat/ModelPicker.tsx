import { Check, ChevronDown, RefreshCw, Sparkles, Wand2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { AUTO_MODEL, useModels } from "../../lib/models";

export default function ModelPicker({
  value,
  onChange,
  disabled,
}: {
  value: string | null;
  onChange: (id: string) => void;
  disabled?: boolean;
}) {
  const { catalog, find, reload, labelFor, autoResolved } = useModels();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const isAuto = !value || value === AUTO_MODEL;
  const resolvedId = isAuto ? autoResolved() : value;
  const resolved = find(resolvedId);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => !root.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={root} className="relative">
      <button
        type="button"
        disabled={disabled || !catalog}
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="listbox"
        aria-expanded={open}
        title={
          isAuto
            ? "Auto: cheapest chat model. Images use OpenAI; video uses Gemini."
            : "Locked to this model for chat. Switch to Auto to let Roarr pick."
        }
        className={`flex h-8 max-w-full items-center gap-1.5 rounded-lg px-2 text-[13px] font-medium text-muted transition-colors hover:bg-hover hover:text-ink disabled:opacity-60 ${open ? "bg-hover text-ink" : ""}`}
      >
        {isAuto ? <Wand2 className="size-3.5 shrink-0 text-agent" /> : <Sparkles className="size-3.5 shrink-0 text-agent" />}
        <span className="truncate">{labelFor(value)}</span>
        <ChevronDown className={`size-3.5 shrink-0 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>

      {open && catalog ? (
        <div
          role="listbox"
          className="absolute bottom-full left-0 z-30 mb-2 max-h-[min(460px,70vh)] w-[320px] max-w-[calc(100vw-3rem)] overflow-y-auto rounded-xl border border-line bg-canvas p-1.5 shadow-pop"
        >
          <button
            role="option"
            aria-selected={isAuto}
            onClick={() => {
              onChange(AUTO_MODEL);
              setOpen(false);
            }}
            className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-sm hover:bg-hover ${isAuto ? "bg-wash font-medium text-link hover:bg-wash" : ""}`}
          >
            <Wand2 className="size-4 shrink-0 text-agent" />
            <span className="flex-1">
              Auto
              <span className="mt-0.5 block text-xs font-normal text-faint">
                Picks the cheapest chat model
                {resolved ? ` · now ${resolved.name}` : ""}. Images → OpenAI, video → Gemini.
              </span>
            </span>
            {isAuto ? <Check className="size-4 shrink-0" /> : null}
          </button>

          <div className="mx-2 my-1.5 border-t border-line" />
          <p className="px-2.5 pb-1 text-[11px] font-medium tracking-[0.08em] text-faint uppercase">Lock a model</p>

          {catalog.providers.map((p) => {
            const usable = p.status === "ready" || p.status === "unverified";
            return (
              <div key={p.id} className="py-1">
                <div className="flex items-baseline justify-between px-2.5 pt-1 pb-0.5">
                  <span className="text-[11px] font-medium tracking-[0.08em] text-faint uppercase">{p.name}</span>
                </div>
                {!usable ? (
                  <p className={`px-2.5 pb-1 text-xs ${p.status === "invalid_key" ? "text-danger" : "text-faint"}`}>{p.message}</p>
                ) : null}
                {usable
                  ? p.models.map((m) => (
                      <button
                        key={m.id}
                        role="option"
                        aria-selected={m.id === value}
                        disabled={!m.available}
                        title={m.unavailable_reason ?? undefined}
                        onClick={() => {
                          onChange(m.id);
                          setOpen(false);
                        }}
                        className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm hover:bg-hover disabled:cursor-not-allowed disabled:opacity-45 disabled:hover:bg-transparent ${m.id === value ? "bg-wash font-medium text-link hover:bg-wash" : ""}`}
                      >
                        <span className="flex-1">
                          {m.name}
                          {m.note ? <span className="ml-1.5 text-xs font-normal text-faint">{m.note}</span> : null}
                          {!m.available && m.unavailable_reason ? (
                            <span className="block text-xs font-normal text-faint">{m.unavailable_reason}</span>
                          ) : null}
                        </span>
                        {m.id === value ? <Check className="size-4 shrink-0" /> : null}
                      </button>
                    ))
                  : null}
              </div>
            );
          })}
          <button
            onClick={() => reload(true)}
            className="mt-1 flex w-full items-center gap-2 border-t border-line px-2.5 pt-2.5 pb-1.5 text-xs font-medium text-link underline-offset-4 hover:underline"
          >
            <RefreshCw className="size-3" /> Recheck API keys
          </button>
        </div>
      ) : null}
    </div>
  );
}
