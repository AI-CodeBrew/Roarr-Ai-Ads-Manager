import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { formatDate, formatUsd } from "../../lib/format";
import { toError, useAdminCache } from "./cache";
import type { DashboardData } from "./types";

export default function AdminDashboard() {
  const cache = useAdminCache();
  const [data, setData] = useState<DashboardData | null>(() => cache.peekDashboard());
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    const cached = cache.peekDashboard();
    if (cached) setData(cached);
    cache
      .getDashboard()
      .then((d) => {
        if (!cancelled) setData(d);
      })
      .catch((err) => {
        if (!cancelled) setError(toError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [cache, cache.bump]);

  const c = data?.counts;

  return (
    <div className="mx-auto max-w-5xl space-y-8 px-6 py-8">
      <div>
        <h1 className="font-display text-2xl font-semibold tracking-[-0.02em] text-near">Dashboard</h1>
        <p className="mt-1 text-sm text-muted">Snapshot of accounts and spend.</p>
      </div>

      {error ? <p className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p> : null}

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Pending", value: c?.pending ?? "…", to: "/admin/pending" },
          { label: "Active users", value: c?.active ?? "…", to: "/admin/users?status=active" },
          { label: "Suspended", value: c?.suspended ?? "…", to: "/admin/users?status=suspended" },
          { label: "Spend 30d", value: c ? formatUsd(c.cost_usd_30d) : "…" },
        ].map((t) =>
          t.to ? (
            <Link key={t.label} to={t.to} className="rounded-xl border border-line bg-paper px-4 py-3 shadow-card transition-colors hover:bg-hover">
              <p className="text-[12px] font-medium text-muted">{t.label}</p>
              <p className="mt-1 font-display text-2xl font-semibold tracking-[-0.03em] tabular-nums text-near">{t.value}</p>
            </Link>
          ) : (
            <div key={t.label} className="rounded-xl border border-line bg-paper px-4 py-3 shadow-card">
              <p className="text-[12px] font-medium text-muted">{t.label}</p>
              <p className="mt-1 font-display text-2xl font-semibold tracking-[-0.03em] tabular-nums text-near">{t.value}</p>
            </div>
          ),
        )}
      </section>

      <section className="grid gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-line bg-paper px-4 py-3">
          <p className="text-[12px] font-medium text-muted">Spend total</p>
          <p className="mt-1 text-xl font-semibold tabular-nums">{c ? formatUsd(c.cost_usd_total ?? 0) : "…"}</p>
        </div>
        <div className="rounded-xl border border-line bg-paper px-4 py-3">
          <p className="text-[12px] font-medium text-muted">Total accounts</p>
          <p className="mt-1 text-xl font-semibold tabular-nums">{c?.total ?? "…"}</p>
        </div>
        <div className="rounded-xl border border-line bg-paper px-4 py-3">
          <p className="text-[12px] font-medium text-muted">Runs, 30d</p>
          <p className="mt-1 text-xl font-semibold tabular-nums">{c?.runs_30d ?? "…"}</p>
        </div>
        <div className="rounded-xl border border-line bg-paper px-4 py-3">
          <p className="text-[12px] font-medium text-muted">Rejected</p>
          <p className="mt-1 text-xl font-semibold tabular-nums">{c?.rejected ?? "…"}</p>
        </div>
      </section>

      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="font-display text-lg font-semibold text-near">Recent pending</h2>
          <Link to="/admin/pending" className="text-sm font-medium text-link underline-offset-4 hover:underline">
            View all
          </Link>
        </div>
        {!data ? (
          <p className="text-sm text-muted">Loading…</p>
        ) : data.recent_pending.length === 0 ? (
          <p className="rounded-xl border border-dashed border-line bg-paper px-4 py-6 text-center text-sm text-muted">No pending signups.</p>
        ) : (
          <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-paper">
            {data.recent_pending.map((u) => (
              <li key={u.id} className="flex items-center justify-between gap-3 px-4 py-3">
                <div className="min-w-0">
                  <p className="truncate font-medium text-ink">{u.name}</p>
                  <p className="truncate text-sm text-muted">{u.email}</p>
                </div>
                <p className="shrink-0 text-[12px] text-faint">{formatDate(u.created_at)}</p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
