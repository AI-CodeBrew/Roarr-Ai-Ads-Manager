import { Check, ChevronDown, RefreshCw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useModels } from "../../lib/models";

export default function ModelPicker({ value, onChange, disabled }: { value: string | null; onChange: (id: string) => void; disabled?: boolean }) {
  const { catalog, find, reload } = useModels();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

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

  const current = find(value);

  return (
    <div ref={root} className="relative">
      <button
        type="button"
        disabled={disabled || !catalog}
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="listbox"
        aria-expanded={open}
        className="flex items-center gap-1 rounded-full px-2 py-1 text-sm text-muted underline-offset-4 hover:text-ink hover:underline disabled:opacity-60"
      >
        {current?.name ?? "Choose a model"}
        <ChevronDown className="size-3.5" />
      </button>

      {open && catalog ? (
        <div
          role="listbox"
          className="absolute bottom-full left-0 z-30 mb-2 max-h-[min(460px,70vh)] w-[320px] overflow-y-auto rounded-lg border border-hairline bg-canvas p-1.5"
        >
          {catalog.providers.map((p) => {
            const usable = p.status === "ready" || p.status === "unverified";
            return (
              <div key={p.id} className="py-1">
                <div className="flex items-baseline justify-between px-2.5 pt-1 pb-0.5">
                  <span className="font-mono text-[11px] tracking-[0.08em] text-faint uppercase">{p.name}</span>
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
                        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm hover:bg-stone disabled:cursor-not-allowed disabled:opacity-45 disabled:hover:bg-transparent"
                      >
                        <span className="flex-1">
                          {m.name}
                          {m.note ? <span className="ml-1.5 text-xs text-faint">{m.note}</span> : null}
                          {!m.available && m.unavailable_reason ? (
                            <span className="block text-xs text-faint">{m.unavailable_reason}</span>
                          ) : null}
                        </span>
                        {m.id === value ? <Check className="size-4 text-near" /> : null}
                      </button>
                    ))
                  : null}
              </div>
            );
          })}
          <button
            onClick={() => reload(true)}
            className="mt-1 flex w-full items-center gap-2 border-t border-hairline px-2.5 pt-2 pb-1 text-xs text-link underline-offset-4 hover:underline"
          >
            <RefreshCw className="size-3" /> Recheck API keys
          </button>
        </div>
      ) : null}
    </div>
  );
}
