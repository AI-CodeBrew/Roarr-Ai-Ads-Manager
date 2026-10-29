import type { ReactNode } from "react";

/** One settings screen: a title and a centred column of sections. */
export function SettingsPage({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-2xl px-5 py-8 sm:px-8 sm:py-10">
        <h1 className="font-display text-[28px] leading-tight font-normal tracking-[-0.56px]">{title}</h1>
        {description ? <p className="mt-1.5 text-sm text-muted">{description}</p> : null}
        <div className="mt-8 space-y-8">{children}</div>
      </div>
    </div>
  );
}

export function SettingsSection({ heading, action, children }: { heading: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section>
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="font-mono text-[11px] tracking-[0.04em] text-faint uppercase">{heading}</h2>
        {action}
      </div>
      <div className="flex flex-col gap-2.5">{children}</div>
    </section>
  );
}

/** A card: label and description on the left, a value or control on the right (stacked on demand). */
export function SettingsRow({
  title,
  description,
  action,
  stacked = false,
}: {
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  stacked?: boolean;
}) {
  return (
    <div
      className={`flex rounded-xl border border-hairline bg-canvas px-5 py-4 ${
        stacked ? "flex-col gap-3.5" : "items-center justify-between gap-6"
      }`}
    >
      <div className="min-w-0 flex-1">
        <div className="text-sm font-medium tracking-[-0.01em]">{title}</div>
        {description ? <div className="mt-0.5 text-xs leading-relaxed text-faint">{description}</div> : null}
      </div>
      {action ? <div className={`flex shrink-0 items-center gap-2 ${stacked ? "w-full" : ""}`}>{action}</div> : null}
    </div>
  );
}

export type SaveState = "idle" | "saving" | "saved" | "error";

export function SaveButton({ state, disabled, onClick }: { state: SaveState; disabled?: boolean; onClick?: () => void }) {
  const label = state === "saving" ? "Saving…" : state === "saved" ? "Saved" : state === "error" ? "Try again" : "Save";
  return (
    <button
      type={onClick ? "button" : "submit"}
      onClick={onClick}
      disabled={disabled || state === "saving"}
      className="shrink-0 rounded-lg bg-near px-3 py-1.5 text-[13px] font-medium text-white hover:bg-black disabled:bg-near/30"
    >
      {label}
    </button>
  );
}

export const inputClass =
  "min-w-0 flex-1 rounded-lg border border-hairline bg-canvas px-3 py-1.5 text-[13px] outline-none placeholder:text-faint focus:border-focus-form";

export function RoleBadge({ role }: { role: string }) {
  const tone =
    role === "owner" ? "bg-coral-soft/40 text-ink" : role === "admin" ? "bg-wash text-link" : "bg-stone text-muted";
  return <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium capitalize ${tone}`}>{role}</span>;
}

export function Value({ children, mono = false }: { children: ReactNode; mono?: boolean }) {
  return <span className={`text-sm text-muted ${mono ? "font-mono text-[12px]" : ""}`}>{children}</span>;
}
