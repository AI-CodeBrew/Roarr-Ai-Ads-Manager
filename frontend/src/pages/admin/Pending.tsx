import { Check, X } from "lucide-react";
import { useEffect, useState } from "react";
import { formatDate } from "../../lib/format";
import { toError, useAdminCache } from "./cache";
import type { AdminUserCard } from "./types";

export default function AdminPending() {
  const cache = useAdminCache();
  const [rows, setRows] = useState<AdminUserCard[] | null>(() => cache.peekPending());
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const cached = cache.peekPending();
    if (cached) setRows(cached);
    cache
      .getPending()
      .then((r) => {
        if (!cancelled) setRows(r);
      })
      .catch((err) => {
        if (!cancelled) setError(toError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [cache, cache.bump]);

  async function decide(id: string, kind: "approve" | "reject") {
    setBusyId(id);
    setError("");
    // Optimistic remove
    setRows((prev) => prev?.filter((u) => u.id !== id) ?? prev);
    try {
      if (kind === "approve") await cache.approve(id);
      else await cache.reject(id);
    } catch (err) {
      setError(toError(err));
      // Restore from cache after failed mutation
      setRows(cache.peekPending());
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-6 py-8">
      <div>
        <h1 className="font-display text-2xl font-semibold tracking-[-0.02em] text-near">Pending requests</h1>
        <p className="mt-1 text-sm text-muted">Approve to let them sign in. Reject locks them out.</p>
      </div>
      {error ? <p className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p> : null}
      {!rows ? (
        <p className="text-sm text-muted">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="rounded-xl border border-dashed border-line bg-paper px-4 py-8 text-center text-sm text-muted">No pending signups.</p>
      ) : (
        <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-paper shadow-card">
          {rows.map((u) => (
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
                  onClick={() => void decide(u.id, "approve")}
                  className="inline-flex h-9 items-center gap-1.5 rounded-[10px] bg-near px-3 text-sm font-medium text-white hover:bg-ink disabled:opacity-50"
                >
                  <Check className="size-4" /> Approve
                </button>
                <button
                  type="button"
                  disabled={busyId === u.id}
                  onClick={() => void decide(u.id, "reject")}
                  className="inline-flex h-9 items-center gap-1.5 rounded-[10px] border border-line bg-surface px-3 text-sm font-medium text-ink hover:bg-hover disabled:opacity-50"
                >
                  <X className="size-4" /> Reject
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
