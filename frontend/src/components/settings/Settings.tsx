import type { ReactNode } from "react";

/** One settings screen: a title band, then a column of sections. */
export function SettingsPage({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <div className="min-h-0 flex-1 overflow-y-auto bg-paper">
      <div className="mx-auto w-full max-w-3xl px-5 py-8 sm:px-8 sm:py-10">
        <header className="border-b border-line pb-6">
          <h1 className="font-display text-[26px] leading-tight font-semibold tracking-[-0.02em] text-near">{title}</h1>
          {description ? <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-muted">{description}</p> : null}
        </header>
        <div className="mt-8 space-y-9">{children}</div>
      </div>
    </div>
  );
}

export function SettingsSection({ heading, action, children }: { heading: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section>
      <div className="mb-3 flex min-h-7 items-center justify-between gap-3">
        <h2 className="text-[11px] font-medium tracking-[0.08em] text-faint uppercase">{heading}</h2>
        {action}
      </div>
      <div className="flex flex-col gap-2.5">{children}</div>
    </section>
  );
}

export const cardClass = "rounded-xl border border-line bg-canvas shadow-card";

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
    <div className={`flex ${cardClass} px-5 py-4 ${stacked ? "flex-col gap-3.5" : "items-center justify-between gap-6"}`}>
      <div className="min-w-0 flex-1">
        <div className="text-sm font-semibold tracking-[-0.01em]">{title}</div>
        {description ? <div className="mt-0.5 text-[13px] leading-relaxed text-muted">{description}</div> : null}
      </div>
      {action ? <div className={`flex shrink-0 items-center gap-2 ${stacked ? "w-full" : ""}`}>{action}</div> : null}
    </div>
  );
}

/** A headline number with its label and a line of context. */
export function StatTile({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
  return (
    <div className={`${cardClass} px-5 py-4`}>
      <p className="text-[13px] text-muted">{label}</p>
      <p className="mt-1.5 font-display text-[28px] leading-none font-semibold tracking-[-0.02em] text-near tabular-nums">{value}</p>
      {note ? <p className="mt-2 text-[12px] leading-snug text-faint">{note}</p> : null}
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
      className="h-9 shrink-0 rounded-[10px] bg-near px-4 text-[13px] font-medium text-white transition-colors hover:bg-near-hover disabled:cursor-not-allowed disabled:opacity-40"
    >
      {label}
    </button>
  );
}

/** A quiet text button for secondary actions inside settings cards. */
export const quietButton =
  "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg px-2.5 text-[13px] font-medium text-muted transition-colors hover:bg-hover hover:text-ink";

export const inputClass =
  "h-9 min-w-0 flex-1 rounded-[10px] border border-line bg-canvas px-3 text-[13.5px] outline-none placeholder:text-faint focus:border-focus focus:ring-4 focus:ring-focus/15";

export function RoleBadge({ role }: { role: string }) {
  const tone = role === "owner" ? "bg-near text-white" : role === "admin" ? "bg-wash text-link" : "bg-stone text-muted";
  return <span className={`rounded-full px-2.5 py-0.5 text-[11.5px] font-medium capitalize ${tone}`}>{role}</span>;
}

export function Value({ children, mono = false }: { children: ReactNode; mono?: boolean }) {
  return <span className={`text-sm text-muted ${mono ? "font-mono text-[12px]" : ""}`}>{children}</span>;
}
