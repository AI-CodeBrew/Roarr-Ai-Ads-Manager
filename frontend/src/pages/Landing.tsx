import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { Button, Logo } from "../components/ui";
import { BRAND, COMPANY, COMPANY_URL } from "../lib/brand";

/** Marketing home: brand-led hero, then one short proof section. */
export default function LandingPage() {
  return (
    <div className="min-h-full bg-canvas text-ink">
      <header className="absolute inset-x-0 top-0 z-20 flex items-center justify-between px-5 py-5 sm:px-8 lg:px-12">
        <Logo size="lg" onNavy className="landing-nav-logo" />
        <div className="flex items-center gap-2 sm:gap-3">
          <Link
            to="/login"
            className="rounded-[10px] px-3.5 py-2 text-sm font-medium text-white/80 transition-colors hover:bg-white/10 hover:text-white"
          >
            Log in
          </Link>
          <Link to="/signup">
            <Button size="sm" variant="inverse">
              Start free
            </Button>
          </Link>
        </div>
      </header>

      <section className="brand-surface relative isolate min-h-[100svh] overflow-x-hidden text-white">
        <div className="landing-orb landing-orb-a" aria-hidden />
        <div className="landing-orb landing-orb-b" aria-hidden />
        <div className="landing-grid" aria-hidden />

        <div className="relative z-10 mx-auto grid min-h-[100svh] max-w-[1200px] content-center items-center gap-8 px-5 py-24 sm:px-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] lg:gap-10 lg:px-12">
          <div className="landing-hero-copy relative z-20 flex max-w-[34rem] flex-col">
            <p className="font-display text-[clamp(2.25rem,6.5vw,4.75rem)] leading-[0.92] font-semibold tracking-[-0.045em]">
              {BRAND}
            </p>
            <h1 className="mt-4 max-w-[22ch] font-display text-[clamp(1.35rem,3.2vw,2.35rem)] leading-[1.15] font-semibold tracking-[-0.03em] text-white/95">
              An AI agent for your store and your ads.
            </h1>
            <p className="mt-3 max-w-[36ch] text-[15px] leading-relaxed text-white/70 sm:text-base">
              Reads your real Shopify and Meta data, plans the work, and asks before it changes anything.
            </p>
            <div className="mt-6 flex flex-wrap items-center gap-3">
              <Link to="/signup" className="inline-flex">
                <Button variant="inverse" className="h-12 min-w-[148px] px-6">
                  Start free
                  <ArrowRight className="size-4" />
                </Button>
              </Link>
              <Link to="/login" className="inline-flex">
                <Button variant="onBrand" className="h-12 px-6">
                  Log in
                </Button>
              </Link>
            </div>
          </div>

          <div className="landing-stage pointer-events-none relative z-10 hidden min-h-[420px] lg:block">
            <ProductStage />
          </div>
        </div>

        <div className="relative z-10 border-t border-white/10 px-5 py-4 sm:px-8 lg:hidden">
          <div className="landing-stage-mobile mx-auto max-w-lg overflow-hidden rounded-2xl border border-white/15 bg-white/5 shadow-pop">
            <ProductStage compact />
          </div>
        </div>
      </section>

      <section className="border-t border-line bg-paper px-5 py-16 sm:px-8 lg:px-12 lg:py-20">
        <div className="mx-auto max-w-[960px]">
          <h2 className="landing-section-in font-display text-[clamp(1.6rem,3vw,2.1rem)] font-semibold tracking-[-0.03em] text-near">
            Built for merchants who want clarity, not another dashboard.
          </h2>
          <p className="landing-section-in mt-3 max-w-[52ch] text-[15px] leading-relaxed text-muted [animation-delay:80ms]">
            Connect your store and ad account once. Ask in plain language. Get campaign-level numbers, audits, and next steps — with you approving every write.
          </p>
          <ul className="mt-10 grid gap-8 sm:grid-cols-3">
            {[
              {
                title: "Real account data",
                text: "Pulls live Meta and Shopify reads through a sandbox — credentials never leave the backend.",
              },
              {
                title: "Campaign-wise clarity",
                text: "Reach, spend, ROAS, CPR and the rest, per campaign when you ask — not only account totals.",
              },
              {
                title: "You stay in control",
                text: "Pauses, budgets, and writes wait for your approval before anything changes live.",
              },
            ].map((item, i) => (
              <li
                key={item.title}
                className="landing-section-in border-t border-line pt-5"
                style={{ animationDelay: `${120 + i * 70}ms` }}
              >
                <p className="font-display text-[17px] font-semibold tracking-[-0.02em] text-near">{item.title}</p>
                <p className="mt-2 text-sm leading-relaxed text-muted">{item.text}</p>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-6 text-sm text-muted sm:px-8 lg:px-12">
        <Logo />
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span>
            A product by{" "}
            <a href={COMPANY_URL} target="_blank" rel="noreferrer" className="font-medium text-ink underline-offset-4 hover:underline">
              {COMPANY}
            </a>
          </span>
          <span className="text-faint">·</span>
          <Link to="/privacy" className="hover:text-ink">
            Privacy
          </Link>
          <span className="text-faint">·</span>
          <Link to="/data-deletion" className="hover:text-ink">
            Data deletion
          </Link>
          <span className="text-faint">·</span>
          <span>© {new Date().getFullYear()} {BRAND}</span>
        </p>
      </footer>
    </div>
  );
}

function ProductStage({ compact = false }: { compact?: boolean }) {
  return (
    <div className={`landing-product relative ${compact ? "p-4" : "h-full p-2"}`}>
      <div className="landing-product-glow" aria-hidden />
      <div
        className={`relative overflow-hidden rounded-[18px] border border-white/20 bg-[#0c0a4a]/90 shadow-pop backdrop-blur-sm ${
          compact ? "min-h-[220px]" : "h-full min-h-[420px]"
        }`}
      >
        <div className="flex items-center gap-2 border-b border-white/10 px-4 py-3">
          <span className="size-2.5 rounded-full bg-white/25" />
          <span className="size-2.5 rounded-full bg-white/25" />
          <span className="size-2.5 rounded-full bg-white/25" />
          <span className="ml-3 text-[12px] text-white/45">Workspace · Meta audit</span>
        </div>
        <div className="space-y-4 p-5">
          <div className="max-w-[85%] rounded-2xl rounded-tl-md bg-white/10 px-4 py-3 text-[13px] leading-relaxed text-white/85">
            Show last 30 days campaign-wise: Reach, spend, ROAS, CPR.
          </div>
          <div className="landing-typing ml-auto max-w-[92%] rounded-2xl rounded-tr-md border border-white/10 bg-white/[0.06] px-4 py-3">
            <p className="text-[12px] font-medium text-accent">Planning · reading Meta insights</p>
            <div className="mt-3 overflow-hidden rounded-lg border border-white/10">
              <div className="grid grid-cols-4 gap-px bg-white/10 text-[10px] text-white/55">
                {["Campaign", "Spend", "ROAS", "CPR"].map((h) => (
                  <div key={h} className="bg-[#12105a] px-2 py-1.5 font-medium">
                    {h}
                  </div>
                ))}
              </div>
              {[
                ["IG_Relaunch", "Rs 48.2k", "2.41", "Rs 1.9k"],
                ["AOB_ATC", "Rs 31.0k", "1.88", "Rs 2.2k"],
                ["Kitchen_121", "Rs 13.3k", "1.14", "Rs 2.2k"],
              ].map((row) => (
                <div key={row[0]} className="grid grid-cols-4 gap-px bg-white/5 text-[10px] text-white/80">
                  {row.map((cell) => (
                    <div key={cell} className="bg-[#0c0a4a] px-2 py-1.5">
                      {cell}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
