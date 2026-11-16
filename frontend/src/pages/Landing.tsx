import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { Button, Logo } from "../components/ui";
import { BRAND, COMPANY, COMPANY_URL } from "../lib/brand";

/** Simple one-pager: brand hero + product visual + footer. */
export default function LandingPage() {
  return (
    <div className="min-h-full bg-canvas text-ink">
      <section className="brand-surface relative isolate flex min-h-[100svh] flex-col overflow-x-hidden text-white">
        <div className="landing-orb landing-orb-a" aria-hidden />
        <div className="landing-orb landing-orb-b" aria-hidden />
        <div className="landing-grid" aria-hidden />

        <header className="relative z-20 flex items-center justify-between px-5 py-5 sm:px-8 lg:px-12">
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

        <div className="relative z-10 mx-auto grid w-full max-w-[1200px] flex-1 content-center items-center gap-10 px-5 py-10 sm:px-8 lg:grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)] lg:gap-12 lg:px-12 lg:py-6">
          <div className="landing-hero-copy relative z-20 flex max-w-[34rem] flex-col">
            <p className="font-display text-[clamp(2.75rem,7vw,5.25rem)] leading-[0.9] font-semibold tracking-[-0.05em]">
              {BRAND}
            </p>
            <h1 className="mt-5 max-w-[20ch] font-display text-[clamp(1.35rem,3vw,2.15rem)] leading-[1.18] font-semibold tracking-[-0.03em] text-white/95">
              An AI agent for your store and your ads.
            </h1>
            <p className="mt-3 max-w-[34ch] text-[15px] leading-relaxed text-white/70 sm:text-base">
              Connects to Shopify and Meta, plans the work, and asks before it changes anything.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-3">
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

          <div className="landing-stage pointer-events-none relative z-10 hidden min-h-[400px] lg:block">
            <ProductStage />
          </div>
        </div>

        <div className="relative z-10 px-5 pb-8 sm:px-8 lg:hidden">
          <div className="landing-stage-mobile mx-auto max-w-lg overflow-hidden rounded-2xl border border-white/15 bg-white/5 shadow-pop">
            <ProductStage compact />
          </div>
        </div>

        <footer className="relative z-20 mt-auto flex flex-wrap items-center justify-between gap-3 border-t border-white/10 px-5 py-4 text-[12px] text-white/50 sm:px-8 lg:px-12">
          <p>
            A product by{" "}
            <a href={COMPANY_URL} target="_blank" rel="noreferrer" className="text-white/75 underline-offset-4 hover:underline">
              {COMPANY}
            </a>
          </p>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Link to="/privacy" className="hover:text-white/80">
              Privacy
            </Link>
            <span className="text-white/25">·</span>
            <Link to="/data-deletion" className="hover:text-white/80">
              Data deletion
            </Link>
            <span className="text-white/25">·</span>
            <span>© {new Date().getFullYear()} {BRAND}</span>
          </p>
        </footer>
      </section>
    </div>
  );
}

function ProductStage({ compact = false }: { compact?: boolean }) {
  return (
    <div className={`landing-product relative ${compact ? "p-4" : "h-full p-2"}`}>
      <div className="landing-product-glow" aria-hidden />
      <div
        className={`relative overflow-hidden rounded-[18px] border border-white/20 bg-[#0c0a4a]/90 shadow-pop backdrop-blur-sm ${
          compact ? "min-h-[220px]" : "h-full min-h-[400px]"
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
