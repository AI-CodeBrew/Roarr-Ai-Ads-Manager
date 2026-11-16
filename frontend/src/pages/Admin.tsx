import { Check, Shield, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { Logo } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { formatDate, formatUsd, relativeTime } from "../lib/format";

interface PendingUser {
  id: string;
  name: string;
  email: string;
  created_at: string | null;
}

interface AdminUser {
  id: string;
  name: string;
  email: string;
  created_at: string | null;
  is_platform_admin: boolean;
  organizations: { name: string; role: string }[];
  chats_total: number;
  runs_30d: number;
  cost_usd_30d: number;
  connectors: { provider: string; workspace: string }[];
  active_sessions: number;
  last_session_at: string | null;
}

interface Overview {
  pending: PendingUser[];
  users: AdminUser[];
  counts: { pending: number; active: number; runs_30d: number; cost_usd_30d: number };
}

export default function AdminPage() {
  const { me, loading } = useAuth();
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await api<Overview>("/admin/overview"));
      setError("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't load admin data");
    }
  }, []);

  useEffect(() => {
    if (me?.user.is_platform_admin) void load();
  }, [me, load]);

  if (loading) {
    return (
      <div className="grid h-full place-items-center" role="status" aria-label="Loading">
        <Logo className="animate-pulse" />
      </div>
    );
  }
  if (!me) return <Navigate to="/login" replace />;
  if (!me.user.is_platform_admin) return <Navigate to="/chat" replace />;

  async function decide(userId: string, status: "approved" | "rejected") {
    setBusyId(userId);
    try {
      await api(`/admin/users/${userId}/approval`, { method: "POST", json: { status } });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't update approval");
    } finally {
      setBusyId(null);
    }
  }

  const counts = data?.counts;

  return (
    <div className="min-h-full bg-canvas">
      <header className="border-b border-line bg-paper">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-4">
          <div className="flex items-center gap-3">
            <Link to="/chat" className="shrink-0">
              <Logo />
            </Link>
            <span className="hidden h-5 w-px bg-line sm:block" aria-hidden />
            <div className="flex items-center gap-2 text-ink">
              <Shield className="size-4 text-muted" />
              <h1 className="font-display text-lg font-semibold tracking-[-0.02em]">Admin</h1>
            </div>
          </div>
          <Link to="/chat" className="text-sm font-medium text-link underline-offset-4 hover:underline">
            Back to app
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-8 px-5 py-8">
        {error ? (
          <p className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p>
        ) : null}

        <section className="grid gap-3 sm:grid-cols-4">
          {[
            { label: "Pending signups", value: counts?.pending ?? "…" },
            { label: "Active users", value: counts?.active ?? "…" },
            { label: "Runs, 30d", value: counts?.runs_30d ?? "…" },
            { label: "Spend, 30d", value: counts ? formatUsd(counts.cost_usd_30d) : "…" },
          ].map((t) => (
            <div key={t.label} className="rounded-xl border border-line bg-paper px-4 py-3 shadow-card">
              <p className="text-[12px] font-medium text-muted">{t.label}</p>
              <p className="mt-1 font-display text-2xl font-semibold tracking-[-0.03em] tabular-nums text-near">
                {t.value}
              </p>
            </div>
          ))}
        </section>

        <section>
          <div className="mb-3 flex items-end justify-between gap-3">
            <div>
              <h2 className="font-display text-xl font-semibold tracking-[-0.02em] text-near">Pending requests</h2>
              <p className="mt-1 text-sm text-muted">New signups stay locked out until you approve them.</p>
            </div>
          </div>
          {!data ? (
            <p className="text-sm text-muted">Loading…</p>
          ) : data.pending.length === 0 ? (
            <p className="rounded-xl border border-dashed border-line bg-paper px-4 py-8 text-center text-sm text-muted">
              No pending signups.
            </p>
          ) : (
            <div className="overflow-hidden rounded-xl border border-line bg-paper shadow-card">
              <ul className="divide-y divide-line">
                {data.pending.map((u) => (
                  <li key={u.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-5">
                    <div className="min-w-0">
                      <p className="truncate font-medium text-ink">{u.name}</p>
                      <p className="truncate text-sm text-muted">{u.email}</p>
                      <p className="mt-0.5 text-[12px] text-faint">Signed up {formatDate(u.created_at)}</p>
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={busyId === u.id}
                        onClick={() => void decide(u.id, "approved")}
                        className="inline-flex h-9 items-center gap-1.5 rounded-[10px] bg-near px-3 text-sm font-medium text-white hover:bg-ink disabled:opacity-50"
                      >
                        <Check className="size-4" /> Approve
                      </button>
                      <button
                        type="button"
                        disabled={busyId === u.id}
                        onClick={() => void decide(u.id, "rejected")}
                        className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-line bg-surface px-3 text-sm font-medium text-ink hover:bg-hover disabled:opacity-50"
                      >
                        <X className="size-4" /> Reject
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>

        <section>
          <div className="mb-3">
            <h2 className="font-display text-xl font-semibold tracking-[-0.02em] text-near">Active users</h2>
            <p className="mt-1 text-sm text-muted">Who’s in, what they’ve connected, and how much they run.</p>
          </div>
          {!data ? (
            <p className="text-sm text-muted">Loading…</p>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-line bg-paper shadow-card">
              <table className="w-full min-w-[720px] text-sm">
                <thead>
                  <tr className="bg-canvas text-left text-[12px] text-muted">
                    <th className="px-5 py-2.5 font-medium">User</th>
                    <th className="px-3 py-2.5 font-medium">Uses</th>
                    <th className="px-3 py-2.5 text-right font-medium">Chats</th>
                    <th className="px-3 py-2.5 text-right font-medium">Runs 30d</th>
                    <th className="px-3 py-2.5 text-right font-medium">Spend 30d</th>
                    <th className="px-5 py-2.5 text-right font-medium">Last session</th>
                  </tr>
                </thead>
                <tbody>
                  {data.users.map((u) => {
                    const providers = [...new Set(u.connectors.map((c) => c.provider))];
                    return (
                      <tr key={u.id} className="border-t border-line align-top">
                        <td className="px-5 py-3">
                          <p className="font-medium text-ink">
                            {u.name}
                            {u.is_platform_admin ? (
                              <span className="ml-2 rounded-md bg-stone px-1.5 py-0.5 text-[11px] font-medium text-muted">
                                admin
                              </span>
                            ) : null}
                          </p>
                          <p className="text-[13px] text-muted">{u.email}</p>
                          <p className="mt-0.5 text-[12px] text-faint">
                            {u.organizations[0]?.name ?? "—"} · since {formatDate(u.created_at)}
                          </p>
                        </td>
                        <td className="px-3 py-3">
                          {providers.length ? (
                            <div className="flex flex-wrap gap-1">
                              {providers.map((p) => (
                                <span
                                  key={p}
                                  className="rounded-md border border-line bg-canvas px-1.5 py-0.5 text-[11px] font-medium capitalize text-ink"
                                >
                                  {p}
                                </span>
                              ))}
                            </div>
                          ) : (
                            <span className="text-faint">No connectors</span>
                          )}
                          {u.connectors.length ? (
                            <p className="mt-1 max-w-[200px] truncate text-[11px] text-faint">
                              {u.connectors.map((c) => c.workspace).filter((v, i, a) => a.indexOf(v) === i).join(", ")}
                            </p>
                          ) : null}
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-muted">{u.chats_total}</td>
                        <td className="px-3 py-3 text-right tabular-nums text-muted">{u.runs_30d}</td>
                        <td className="px-3 py-3 text-right font-medium tabular-nums">{formatUsd(u.cost_usd_30d)}</td>
                        <td className="px-5 py-3 text-right text-muted">
                          {u.last_session_at ? relativeTime(u.last_session_at) : "—"}
                          {u.active_sessions ? (
                            <span className="mt-0.5 block text-[11px] text-faint">{u.active_sessions} open</span>
                          ) : null}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
