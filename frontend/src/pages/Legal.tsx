import { useEffect, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Logo } from "../components/ui";
import { BRAND, COMPANY, COMPANY_URL } from "../lib/brand";

function Shell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="min-h-full bg-canvas text-ink">
      <header className="flex items-center justify-between border-b border-line px-5 py-4 sm:px-8">
        <Link to="/">
          <Logo />
        </Link>
        <Link to="/login" className="text-sm font-medium text-muted hover:text-ink">
          Log in
        </Link>
      </header>
      <main className="mx-auto max-w-[720px] px-5 py-12 sm:px-8">
        <h1 className="font-display text-[clamp(1.75rem,3vw,2.25rem)] font-semibold tracking-[-0.03em] text-near">
          {title}
        </h1>
        <div className="mt-8 space-y-4 text-[15px] leading-relaxed text-muted">{children}</div>
      </main>
      <footer className="border-t border-line px-5 py-6 text-sm text-muted sm:px-8">
        <p>
          A product by{" "}
          <a href={COMPANY_URL} className="font-medium text-ink underline-offset-4 hover:underline">
            {COMPANY}
          </a>
          . © {new Date().getFullYear()} {BRAND}.
        </p>
      </footer>
    </div>
  );
}

export function PrivacyPage() {
  return (
    <Shell title="Privacy policy">
      <p>
        {BRAND} is an AI assistant for merchants. It is a product of{" "}
        <a href={COMPANY_URL} className="text-link underline-offset-4 hover:underline">
          {COMPANY}
        </a>
        .
      </p>
      <p>
        We process account details you create (name, email), workspace content (chats, files, approvals), and
        credentials you connect (Shopify / Meta tokens) so the product can run. Meta and Shopify data is read through
        our backend on your behalf; credentials are not sent into sandbox code.
      </p>
      <p>
        We do not sell personal data. You can disconnect integrations, delete chats, or close your account from the
        product. For Meta-linked deletion requests, Meta may call our data-deletion endpoint; you can track status at{" "}
        <Link to="/data-deletion" className="text-link underline-offset-4 hover:underline">
          /data-deletion
        </Link>
        .
      </p>
      <p>
        Full company policy:{" "}
        <a href={`${COMPANY_URL}/privacy`} className="text-link underline-offset-4 hover:underline">
          {COMPANY_URL}/privacy
        </a>
        . Contact: support via {COMPANY}.
      </p>
    </Shell>
  );
}

export function DataDeletionPage() {
  const [params] = useSearchParams();
  const code = params.get("code")?.trim() || "";
  const [state, setState] = useState<"idle" | "loading" | "ok" | "missing">("idle");
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!code) {
      setState("idle");
      return;
    }
    let cancelled = false;
    setState("loading");
    fetch(`/api/meta/data-deletion?code=${encodeURIComponent(code)}`)
      .then(async (res) => {
        if (cancelled) return;
        if (!res.ok) {
          setState("missing");
          setMessage("We could not find that confirmation code.");
          return;
        }
        const body = (await res.json()) as { message?: string; confirmation_code?: string; status?: string };
        setState("ok");
        setMessage(body.message || "Deletion request completed.");
      })
      .catch(() => {
        if (!cancelled) {
          setState("missing");
          setMessage("Could not reach the deletion status service.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [code]);

  return (
    <Shell title="Data deletion">
      <p>
        If you remove {BRAND} from Meta or request data deletion through Facebook, Meta notifies us. We clear
        Meta-linked data for that request and give you a confirmation code.
      </p>
      {code ? (
        <div className="rounded-[12px] border border-line bg-paper p-4 text-ink">
          <p className="text-sm font-medium">Confirmation code</p>
          <p className="mt-1 font-mono text-sm">{code}</p>
          <p className="mt-3 text-sm text-muted">
            {state === "loading" ? "Checking status…" : null}
            {state === "ok" ? message : null}
            {state === "missing" ? message : null}
          </p>
        </div>
      ) : (
        <p>
          Open this page with the confirmation code from Meta (or from our callback response), for example{" "}
          <code className="rounded bg-hover px-1.5 py-0.5 text-[13px] text-ink">/data-deletion?code=…</code>.
        </p>
      )}
      <p>
        Privacy details:{" "}
        <Link to="/privacy" className="text-link underline-offset-4 hover:underline">
          /privacy
        </Link>
        .
      </p>
    </Shell>
  );
}
