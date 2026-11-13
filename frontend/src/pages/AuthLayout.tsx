import { MessagesSquare, ShieldCheck, Store, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Logo } from "../components/ui";
import { BRAND, BRAND_URL } from "../lib/brand";

const POINTS: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: Store, title: "Works from your real data", text: "Reads your connected store and ad account, and researches the web." },
  { icon: MessagesSquare, title: "Plans and does the work", text: "Breaks big jobs into steps and brings in helper agents." },
  { icon: ShieldCheck, title: "You stay in control", text: "Asks before it changes anything in your store or ads." },
];

/** Sign-in and sign-up: the brand panel on the left (wide screens), the form on the right. */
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
      <aside className="brand-surface relative hidden w-[46%] max-w-[620px] flex-col justify-between overflow-hidden p-12 text-white lg:flex">
        <Logo onNavy size="lg" />
        <div>
          <h2 className="max-w-md font-display text-[38px] leading-[1.1] font-semibold tracking-[-0.03em]">
            An AI agent for your store and your ads.
          </h2>
          <ul className="mt-10 space-y-6">
            {POINTS.map((p) => (
              <li key={p.title} className="flex gap-4">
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
        <p className="text-[13px] text-white/55">
          A product by{" "}
          <a href={BRAND_URL} target="_blank" rel="noreferrer" className="font-medium text-white/85 underline-offset-4 hover:underline">
            {BRAND}
          </a>
        </p>
      </aside>

      <main className="flex min-h-full flex-1 flex-col items-center justify-center px-5 py-12">
        <div className="rise-in w-full max-w-[400px]">
          <Logo className="mb-10 lg:hidden" />
          <h1 className="font-display text-[30px] leading-tight font-semibold tracking-[-0.025em] text-near">{title}</h1>
          {subtitle ? <p className="mt-2 text-[15px] text-muted">{subtitle}</p> : null}
          <div className="mt-8">{children}</div>
          <p className="mt-7 text-sm text-muted">{footer}</p>
        </div>
      </main>
    </div>
  );
}
