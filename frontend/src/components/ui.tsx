import { X } from "lucide-react";
import { useEffect, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { BRAND, BRAND_MARK } from "../lib/brand";

/** The FynkTech mark (orange bars). Slight ring on navy so the cream tile stays crisp. */
export function Mark({ className = "size-7", onNavy = false }: { className?: string; onNavy?: boolean }) {
  return (
    <img
      src={BRAND_MARK}
      alt=""
      className={`shrink-0 rounded-[10px] object-cover ${onNavy ? "ring-1 ring-white/25" : "ring-1 ring-black/5"} ${className}`}
    />
  );
}

export function Logo({ className = "", onNavy = false, size = "md" }: { className?: string; onNavy?: boolean; size?: "md" | "lg" }) {
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <Mark className={size === "lg" ? "size-9" : "size-7"} onNavy={onNavy} />
      <span
        className={`font-display leading-none font-semibold tracking-[-0.02em] ${size === "lg" ? "text-[20px]" : "text-[16px]"} ${
          onNavy ? "text-white" : "text-near"
        }`}
      >
        {BRAND}
      </span>
    </span>
  );
}

type Variant = "primary" | "secondary" | "ghost" | "danger" | "inverse" | "onBrand";
const variants: Record<Variant, string> = {
  primary: "bg-near text-white shadow-card hover:bg-near-hover disabled:opacity-45",
  secondary: "border border-line bg-canvas text-ink shadow-card hover:bg-hover disabled:opacity-50",
  ghost: "bg-transparent text-muted hover:bg-hover hover:text-ink disabled:opacity-50",
  danger: "border border-danger/30 bg-canvas text-danger hover:bg-danger-soft disabled:opacity-50",
  /** White fill for navy / brand surfaces — use instead of overriding primary colors. */
  inverse: "bg-white text-near shadow-card hover:bg-white/90 disabled:opacity-45",
  /** Outline on navy / brand surfaces. */
  onBrand: "border border-white/25 bg-transparent text-white hover:bg-white/10 disabled:opacity-50",
};
const sizes = {
  md: "h-11 px-5 text-sm",
  sm: "h-9 px-3.5 text-[13px]",
};

export function Button({
  variant = "primary",
  size = "md",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: keyof typeof sizes }) {
  return (
    <button
      className={`inline-flex shrink-0 items-center justify-center gap-2 rounded-[10px] font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed ${variants[variant]} ${sizes[size]} ${className}`}
      {...props}
    />
  );
}

export function Field({
  label,
  error,
  hint,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; error?: string; hint?: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-[13px] font-medium text-ink">{label}</span>
      <input
        className={`h-11 w-full rounded-[10px] border bg-surface px-3.5 text-[15px] outline-none transition-shadow placeholder:text-faint focus:ring-4 ${
          error ? "border-danger focus:ring-danger/15" : "border-line focus:border-focus focus:ring-focus/15"
        }`}
        {...props}
      />
      {error ? <span className="mt-1.5 block text-[13px] text-danger">{error}</span> : null}
      {!error && hint ? <span className="mt-1.5 block text-[13px] text-faint">{hint}</span> : null}
    </label>
  );
}

export function FormError({ children }: { children?: ReactNode }) {
  if (!children) return null;
  return <p className="rounded-[10px] border border-danger/25 bg-danger-soft px-3.5 py-2.5 text-sm text-danger">{children}</p>;
}

/** A modal dialog: title, optional description, then the body. Escape or the backdrop closes it. */
export function Dialog({
  title,
  description,
  onClose,
  children,
  wide = false,
}: {
  title: string;
  description?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return createPortal(
    <div className="fixed inset-0 z-[80] grid place-items-center overflow-y-auto bg-near/40 p-4 backdrop-blur-[2px]" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onMouseDown={(e) => e.stopPropagation()}
        className={`rise-in w-full rounded-2xl border border-line bg-canvas shadow-pop ${wide ? "max-w-[560px]" : "max-w-[420px]"}`}
      >
        <div className="flex items-start gap-3 px-6 pt-5">
          <div className="min-w-0 flex-1">
            <h2 className="font-display text-[18px] font-semibold tracking-[-0.01em] text-near">{title}</h2>
            {description ? <p className="mt-1 text-[13.5px] leading-relaxed text-muted">{description}</p> : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="-mt-1 -mr-2 grid size-8 shrink-0 place-items-center rounded-lg text-muted hover:bg-hover hover:text-ink"
          >
            <X className="size-4" />
          </button>
        </div>
        <div className="px-6 pt-5 pb-6">{children}</div>
      </div>
    </div>,
    document.body,
  );
}
