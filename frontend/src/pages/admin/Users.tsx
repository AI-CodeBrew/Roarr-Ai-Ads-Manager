import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { formatCredits, formatDate, formatUsd, relativeTime } from "../../lib/format";
import { toError, useAdminCache } from "./cache";
import type { AdminUser } from "./types";

const FILTERS = [
  { id: "all", label: "All" },
  { id: "active", label: "Active" },
  { id: "suspended", label: "Suspended" },
  { id: "pending", label: "Pending" },
  { id: "rejected", label: "Rejected" },
] as const;

export default function AdminUsers() {
  const cache = useAdminCache();
  const [params, setParams] = useSearchParams();
  const status = params.get("status") || "all";
  const [rows, setRows] = useState<AdminUser[] | null>(() => cache.peekUsers(status));
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [flash, setFlash] = useState("");

  useEffect(() => {
    let cancelled = false;
    const cached = cache.peekUsers(status);
    if (cached) setRows(cached);
    else setRows(null);
    cache
      .getUsers(status)
      .then((r) => {
        if (!cancelled) setRows(r);
      })
      .catch((err) => {
        if (!cancelled) setError(toError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [cache, cache.bump, status]);

  async function setActive(id: string, active: boolean) {
    setBusyId(id);
    setError("");
    // Optimistic row update
    setRows((prev) =>
      prev?.map((u) => (u.id === id ? { ...u, is_active: active } : u)).filter((u) => {
        if (status === "active" && !active) return u.id !== id;
        if (status === "suspended" && active) return u.id !== id;
        return true;
      }) ?? prev,
    );
    try {
      await cache.setActive(id, active);
    } catch (err) {
      setError(toError(err));
      setRows(cache.peekUsers(status));
    } finally {
      setBusyId(null);
    }
  }

  async function resetPassword(id: string) {
    const entered = window.prompt(
      "Enter a new password (min 8 characters), or leave blank to auto-generate.\nTheir current sessions will end.",
    );
    if (entered === null) return; // cancelled
    const manual = entered.trim();
    if (manual && manual.length < 8) {
      setError("Password must be at least 8 characters");
      return;
    }
    setBusyId(id);
    setError("");
    try {
      const password = await cache.resetPassword(id, manual || undefined);
      setFlash(`New password: ${password}`);
      setRows((prev) => prev?.map((u) => (u.id === id ? { ...u, active_sessions: 0 } : u)) ?? prev);
    } catch (err) {
      setError(toError(err));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-6 py-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold tracking-[-0.02em] text-near">Users</h1>
          <p className="mt-1 text-sm text-muted">Edit accounts, credits, spend, and access.</p>
        </div>
        <Link
          to="/admin/users/new"
          className="inline-flex h-9 items-center rounded-[10px] bg-near px-3 text-sm font-medium text-white hover:bg-ink"
        >
          Add user
        </Link>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {FILTERS.map((f) => (
          <button
            key={f.id}
            type="button"
            onClick={() => setParams(f.id === "all" ? {} : { status: f.id })}
            className={`rounded-full px-3 py-1 text-[12px] font-medium ${
              status === f.id ? "bg-near text-white" : "bg-stone text-muted hover:bg-hover"
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      {flash ? (
        <p className="rounded-xl border border-line bg-paper px-4 py-3 text-sm text-ink">
          {flash}{" "}
          <button type="button" className="ml-2 text-link underline" onClick={() => setFlash("")}>
            Dismiss
          </button>
        </p>
      ) : null}
      {error ? <p className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p> : null}

      {!rows ? (
        <p className="text-sm text-muted">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="rounded-xl border border-dashed border-line bg-paper px-4 py-8 text-center text-sm text-muted">No users in this filter.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-line bg-paper shadow-card">
          <table className="w-full min-w-[800px] text-sm">
            <thead>
              <tr className="bg-canvas text-left text-[12px] text-muted">
                <th className="px-5 py-2.5 font-medium">User</th>
                <th className="px-3 py-2.5 font-medium">Status</th>
                <th className="px-3 py-2.5 font-medium">Uses</th>
                <th className="px-3 py-2.5 text-right font-medium">Runs 30d</th>
                <th className="px-3 py-2.5 text-right font-medium">Spend</th>
                <th className="px-3 py-2.5 text-right font-medium">Credits</th>
                <th className="px-3 py-2.5 text-right font-medium">Last seen</th>
                <th className="px-5 py-2.5 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((u) => {
                const suspended = u.approval_status === "approved" && !u.is_active;
                return (
                  <tr key={u.id} className="border-t border-line align-top">
                    <td className="px-5 py-3">
                      <Link to={`/admin/users/${u.id}`} className="font-medium text-ink hover:underline">
                        {u.name}
                      </Link>
                      <p className="text-[13px] text-muted">{u.email}</p>
                      <p className="mt-0.5 text-[12px] text-faint">
                        {u.organizations[0]?.name ?? "—"} · {formatDate(u.created_at)}
                      </p>
                    </td>
                    <td className="px-3 py-3">
                      <span
                        className={`rounded-md px-1.5 py-0.5 text-[11px] font-medium ${
                          u.approval_status === "pending"
                            ? "bg-amber-50 text-amber-800"
                            : u.approval_status === "rejected"
                              ? "bg-red-50 text-red-700"
                              : suspended
                                ? "bg-stone text-muted"
                                : "bg-emerald-50 text-emerald-800"
                        }`}
                      >
                        {u.approval_status === "pending"
                          ? "Pending"
                          : u.approval_status === "rejected"
                            ? "Rejected"
                            : suspended
                              ? "Suspended"
                              : "Active"}
                      </span>
                    </td>
                    <td className="px-3 py-3">
                      {u.connectors.length ? (
                        <div className="flex flex-wrap gap-1">
                          {u.connectors.map((p) => (
                            <span key={p} className="rounded-md border border-line bg-canvas px-1.5 py-0.5 text-[11px] font-medium capitalize">
                              {p}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span className="text-faint">—</span>
                      )}
                    </td>
                    <td className="px-3 py-3 text-right tabular-nums text-muted">{u.runs_30d}</td>
                    <td className="px-3 py-3 text-right font-medium tabular-nums">
                      <div>{formatUsd(u.cost_usd_30d)}</div>
                      <div className="text-[11px] font-normal text-faint">{formatUsd(u.cost_usd_total ?? 0)} total</div>
                    </td>
                    <td className="px-3 py-3 text-right tabular-nums">
                      <div className="font-medium">{formatCredits(u.credits_remaining ?? 0)} left</div>
                      <div className="text-[11px] text-faint">
                        {formatCredits(u.credits_used ?? 0)} / {formatCredits(u.credits_granted ?? 0)}
                      </div>
                    </td>
                    <td className="px-3 py-3 text-right text-muted">{u.last_session_at ? relativeTime(u.last_session_at) : "—"}</td>
                    <td className="px-5 py-3 text-right">
                      <div className="flex flex-wrap justify-end gap-1.5">
                        <Link
                          to={`/admin/users/${u.id}`}
                          className="rounded-lg border border-line px-2 py-1 text-[12px] font-medium hover:bg-hover"
                        >
                          Edit
                        </Link>
                        {u.approval_status === "approved" ? (
                          suspended ? (
                            <button
                              type="button"
                              disabled={busyId === u.id}
                              onClick={() => void setActive(u.id, true)}
                              className="rounded-lg border border-line px-2 py-1 text-[12px] font-medium hover:bg-hover disabled:opacity-50"
                            >
                              Activate
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={busyId === u.id}
                              onClick={() => void setActive(u.id, false)}
                              className="rounded-lg border border-line px-2 py-1 text-[12px] font-medium text-danger hover:bg-danger-soft disabled:opacity-50"
                            >
                              Suspend
                            </button>
                          )
                        ) : null}
                        <button
                          type="button"
                          disabled={busyId === u.id}
                          onClick={() => void resetPassword(u.id)}
                          className="rounded-lg border border-line px-2 py-1 text-[12px] font-medium hover:bg-hover disabled:opacity-50"
                        >
                          Reset pass
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
