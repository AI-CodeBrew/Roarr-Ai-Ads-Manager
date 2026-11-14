import { MessagesSquare, ShieldCheck, Store, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Logo } from "../components/ui";
import { BRAND, COMPANY, COMPANY_URL } from "../lib/brand";

const POINTS: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: Store, title: "Works from your real data", text: "Reads your connected store and ad account, and researches the web." },
  { icon: MessagesSquare, title: "Plans and does the work", text: "Breaks big jobs into steps and brings in helper agents." },
  { icon: ShieldCheck, title: "You stay in control", text: "Asks before it changes anything in your store or ads." },
];

/** Sign-in and sign-up: brand panel on the left (wide screens), form on the right. */
export default function AuthLayout({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
  footer: ReactNode;
}) {
  return (
    <div className="flex min-h-full bg-canvas">
      <aside className="brand-surface relative hidden w-[48%] max-w-[640px] flex-col justify-between overflow-hidden p-12 text-white lg:flex xl:p-14">
        <div className="auth-orb auth-orb-a" aria-hidden />
        <div className="auth-orb auth-orb-b" aria-hidden />
        <div className="landing-grid opacity-40" aria-hidden />

        <Link to="/" className="relative z-10 w-fit transition-opacity hover:opacity-90">
          <Logo onNavy size="lg" />
        </Link>

        <div className="relative z-10 auth-panel-copy">
          <p className="font-display text-[clamp(2.4rem,4vw,3.4rem)] leading-[1.02] font-semibold tracking-[-0.04em]">
            {BRAND}
          </p>
          <h2 className="mt-4 max-w-md font-display text-[28px] leading-[1.15] font-semibold tracking-[-0.03em] text-white/92">
            An AI agent for your store and your ads.
          </h2>
          <ul className="mt-10 space-y-6">
            {POINTS.map((p, i) => (
              <li
                key={p.title}
                className="auth-point flex gap-4"
                style={{ animationDelay: `${140 + i * 90}ms` }}
              >
                <span className="grid size-10 shrink-0 place-items-center rounded-[10px] border border-white/15 bg-white/10">
                  <p.icon className="size-5" />
                </span>
                <span>
                  <span className="block text-[15px] font-semibold">{p.title}</span>
                  <span className="mt-0.5 block max-w-sm text-sm leading-relaxed text-white/70">{p.text}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>

        <p className="relative z-10 text-[13px] text-white/55">
          A product by{" "}
          <a href={COMPANY_URL} target="_blank" rel="noreferrer" className="font-medium text-white/85 underline-offset-4 hover:underline">
            {COMPANY}
          </a>
        </p>
      </aside>

      <main className="relative flex min-h-full flex-1 flex-col items-center justify-center px-5 py-12">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(80%_50%_at_50%_0%,rgba(90,131,255,0.08),transparent_60%)]" aria-hidden />
        <div className="rise-in relative w-full max-w-[400px]">
          <Link to="/" className="mb-10 inline-flex lg:hidden">
            <Logo />
          </Link>
          <h1 className="font-display text-[30px] leading-tight font-semibold tracking-[-0.025em] text-near">{title}</h1>
          {subtitle ? <p className="mt-2 text-[15px] text-muted">{subtitle}</p> : null}
          <div className="mt-8">{children}</div>
          <p className="mt-7 text-sm text-muted">{footer}</p>
        </div>
      </main>
    </div>
  );
}
