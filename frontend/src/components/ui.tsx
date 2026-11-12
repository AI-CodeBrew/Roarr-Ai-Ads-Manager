import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from "react";

export function Logo({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 font-display text-[15px] font-normal tracking-[-0.02em] ${className}`}>
      <img src="/favicon.svg" alt="" className="size-6" />
      Roarr AI
    </span>
  );
}

type Variant = "primary" | "secondary" | "ghost" | "danger";
const variants: Record<Variant, string> = {
  primary: "rounded-full bg-near text-white hover:bg-black disabled:bg-near/40",
  secondary: "rounded-full border border-ink bg-transparent text-ink hover:bg-canvas",
  ghost: "bg-transparent text-ink underline decoration-hairline underline-offset-4 hover:decoration-ink",
  danger: "rounded-full border border-danger/40 bg-transparent text-danger hover:bg-danger-soft",
};
const sizes = {
  md: "px-6 py-3 text-sm font-medium leading-[1.71]",
  sm: "px-4 py-2 text-sm font-medium leading-[1.71]",
};

export function Button({
  variant = "primary",
  size = "md",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: keyof typeof sizes }) {
  const pad = variant === "ghost" ? "px-1 py-2 text-sm font-normal" : sizes[size];
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 transition-colors disabled:cursor-not-allowed ${variants[variant]} ${pad} ${className}`}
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
      <span className="mb-1.5 block text-sm text-ink">{label}</span>
      <input
        className={`w-full rounded border bg-surface px-3 py-3 text-base outline-none transition-colors placeholder:text-faint focus:border-focus-form ${
          error ? "border-danger" : "border-hairline"
        }`}
        {...props}
      />
      {error ? <span className="mt-1.5 block text-sm text-danger">{error}</span> : null}
      {!error && hint ? <span className="mt-1.5 block text-sm text-faint">{hint}</span> : null}
    </label>
  );
}

export function FormError({ children }: { children?: ReactNode }) {
  if (!children) return null;
  return <p className="rounded border border-danger/30 px-3 py-2 text-sm text-danger">{children}</p>;
}
