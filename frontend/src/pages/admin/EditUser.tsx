import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Button, Field, FormError } from "../../components/ui";
import { api } from "../../lib/api";
import { formatCredits, formatDate, formatUsd } from "../../lib/format";
import { toError, useAdminCache } from "./cache";
import type { AdminUser } from "./types";

export default function AdminEditUser() {
  const { userId } = useParams<{ userId: string }>();
  const navigate = useNavigate();
  const cache = useAdminCache();
  const [user, setUser] = useState<AdminUser | null>(null);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [approval, setApproval] = useState("approved");
  const [creditsGranted, setCreditsGranted] = useState("0");
  const [addCredits, setAddCredits] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [error, setError] = useState("");
  const [flash, setFlash] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!userId) return;
    let cancelled = false;
    setLoading(true);
    api<AdminUser>(`/admin/users/${userId}`)
      .then((u) => {
        if (cancelled) return;
        setUser(u);
        setName(u.name);
        setEmail(u.email);
        setIsActive(u.is_active);
        setApproval(u.approval_status);
        setCreditsGranted(String(u.credits_granted ?? 0));
      })
      .catch((err) => {
        if (!cancelled) setError(toError(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [userId]);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!userId) return;
    setBusy(true);
    setError("");
    setFlash("");
    try {
      const granted = Number.parseInt(creditsGranted, 10);
      if (Number.isNaN(granted) || granted < 0) throw new Error("Credits must be a non-negative number");
      const updated = await api<AdminUser>(`/admin/users/${userId}`, {
        method: "PATCH",
        json: {
          name: name.trim(),
          email: email.trim(),
          is_active: isActive,
          approval_status: approval,
          credits_granted: granted,
        },
      });
      setUser(updated);
      setCreditsGranted(String(updated.credits_granted ?? 0));
      cache.patchUser(updated);
      setFlash("Saved");
    } catch (err) {
      setError(toError(err));
    } finally {
      setBusy(false);
    }
  }

  async function grantExtra() {
    if (!userId) return;
    const amount = Number.parseInt(addCredits, 10);
    if (Number.isNaN(amount) || amount === 0) {
      setError("Enter how many credits to add (or a negative number to remove)");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const updated = await api<AdminUser>(`/admin/users/${userId}/credits`, {
        method: "POST",
        json: { amount },
      });
      setUser(updated);
      setCreditsGranted(String(updated.credits_granted ?? 0));
      setAddCredits("");
      cache.patchUser(updated);
      setFlash(amount > 0 ? `Added ${amount.toLocaleString()} credits` : `Removed ${Math.abs(amount).toLocaleString()} credits`);
    } catch (err) {
      setError(toError(err));
    } finally {
      setBusy(false);
    }
  }

  async function setPasswordManual() {
    if (!userId) return;
    const plain = newPassword.trim();
    if (plain.length < 8) {
      setError("Password must be at least 8 characters");
      return;
    }
    if (!confirm("Set this password? Their current sessions will end.")) return;
    setBusy(true);
    setError("");
    try {
      const password = await cache.resetPassword(userId, plain);
      setNewPassword("");
      setFlash(`Password set: ${password}`);
    } catch (err) {
      setError(toError(err));
    } finally {
      setBusy(false);
    }
  }

  async function generatePassword() {
    if (!userId || !confirm("Generate a new password? Their current sessions will end.")) return;
    setBusy(true);
    setError("");
    try {
      const password = await cache.resetPassword(userId);
      setNewPassword("");
      setFlash(`New password: ${password}`);
    } catch (err) {
      setError(toError(err));
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="mx-auto max-w-2xl px-6 py-8">
        <p className="text-sm text-muted">Loading…</p>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="mx-auto max-w-2xl space-y-4 px-6 py-8">
        <p className="text-sm text-danger">{error || "User not found"}</p>
        <Link to="/admin/users" className="text-sm font-medium text-link underline">
          Back to users
        </Link>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6 px-6 py-8">
      <div>
        <Link to="/admin/users" className="text-[12px] font-medium text-muted hover:text-ink">
          ← Users
        </Link>
        <h1 className="mt-2 font-display text-2xl font-semibold tracking-[-0.02em] text-near">Edit user</h1>
        <p className="mt-1 text-sm text-muted">
          Joined {formatDate(user.created_at)}
          {user.organizations[0] ? ` · ${user.organizations[0].name}` : ""}
        </p>
      </div>

      <div className="grid gap-2.5 sm:grid-cols-3">
        <div className="rounded-xl border border-line bg-paper px-4 py-3">
          <p className="text-[11px] font-medium tracking-wide text-faint uppercase">Spend 30d</p>
          <p className="mt-1 text-lg font-semibold tabular-nums">{formatUsd(user.cost_usd_30d)}</p>
        </div>
        <div className="rounded-xl border border-line bg-paper px-4 py-3">
          <p className="text-[11px] font-medium tracking-wide text-faint uppercase">Spend total</p>
          <p className="mt-1 text-lg font-semibold tabular-nums">{formatUsd(user.cost_usd_total ?? 0)}</p>
        </div>
        <div className="rounded-xl border border-line bg-paper px-4 py-3">
          <p className="text-[11px] font-medium tracking-wide text-faint uppercase">Credits left</p>
          <p className="mt-1 text-lg font-semibold tabular-nums">
            {formatCredits(user.credits_remaining ?? 0)}
            <span className="ml-1 text-[12px] font-normal text-muted">
              / {formatCredits(user.credits_granted ?? 0)}
            </span>
          </p>
          <p className="mt-0.5 text-[12px] text-faint">{formatCredits(user.credits_used ?? 0)} used</p>
        </div>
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

      <form onSubmit={save} className="space-y-4 rounded-xl border border-line bg-paper p-5 shadow-card">
        <Field label="Name" value={name} onChange={(e) => setName(e.target.value)} required />
        <Field label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-sm">
            <span className="mb-1.5 block font-medium text-ink">Status</span>
            <select
              className="h-10 w-full rounded-[10px] border border-line bg-canvas px-3 text-sm"
              value={approval}
              onChange={(e) => setApproval(e.target.value)}
            >
              <option value="approved">Approved</option>
              <option value="pending">Pending</option>
              <option value="rejected">Rejected</option>
            </select>
          </label>
          <label className="flex items-end gap-2 pb-2 text-sm">
            <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} className="size-4" />
            <span className="font-medium text-ink">Active (unchecked = suspended)</span>
          </label>
        </div>
        <Field
          label="Credits given"
          type="number"
          min={0}
          value={creditsGranted}
          onChange={(e) => setCreditsGranted(e.target.value)}
          hint="Total allotment for this user. Used credits come from their agent runs."
        />
        <FormError>{null}</FormError>
        <div className="flex flex-wrap gap-2 pt-1">
          <Button type="submit" disabled={busy}>
            {busy ? "Saving…" : "Save changes"}
          </Button>
          <button
            type="button"
            className="inline-flex h-10 items-center px-3 text-sm font-medium text-muted hover:text-ink"
            onClick={() => navigate("/admin/users")}
          >
            Cancel
          </button>
        </div>
      </form>

      <div className="rounded-xl border border-line bg-paper p-5 shadow-card">
        <h2 className="text-sm font-semibold text-ink">Password</h2>
        <p className="mt-1 text-[13px] text-muted">Set one yourself, or auto-generate. Either way ends their current sessions.</p>
        <div className="mt-3 space-y-3">
          <Field
            label="New password"
            type="password"
            autoComplete="new-password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            hint="At least 8 characters"
            placeholder="Enter a password to set manually"
          />
          <div className="flex flex-wrap gap-2">
            <Button type="button" disabled={busy || newPassword.trim().length < 8} onClick={() => void setPasswordManual()}>
              Set password
            </Button>
            <Button type="button" variant="secondary" disabled={busy} onClick={() => void generatePassword()}>
              Auto-generate
            </Button>
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-line bg-paper p-5 shadow-card">
        <h2 className="text-sm font-semibold text-ink">Give credits</h2>
        <p className="mt-1 text-[13px] text-muted">Add to their allotment without changing other fields.</p>
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <div className="w-40">
            <Field
              label="Amount"
              type="number"
              value={addCredits}
              onChange={(e) => setAddCredits(e.target.value)}
              placeholder="e.g. 500"
            />
          </div>
          <Button type="button" variant="secondary" disabled={busy} onClick={() => void grantExtra()}>
            Apply
          </Button>
        </div>
      </div>

      <div className="rounded-xl border border-line bg-paper px-5 py-4 text-sm">
        <h2 className="font-semibold text-ink">Activity</h2>
        <dl className="mt-3 grid gap-2 sm:grid-cols-2">
          <div className="flex justify-between gap-3">
            <dt className="text-muted">Runs (30d / total)</dt>
            <dd className="tabular-nums">
              {user.runs_30d} / {user.runs_total ?? 0}
            </dd>
          </div>
          <div className="flex justify-between gap-3">
            <dt className="text-muted">Chats</dt>
            <dd className="tabular-nums">{user.chats_total}</dd>
          </div>
          <div className="flex justify-between gap-3">
            <dt className="text-muted">Integrations</dt>
            <dd className="capitalize">{user.connectors.length ? user.connectors.join(", ") : "—"}</dd>
          </div>
          <div className="flex justify-between gap-3">
            <dt className="text-muted">Active sessions</dt>
            <dd className="tabular-nums">{user.active_sessions}</dd>
          </div>
        </dl>
      </div>
    </div>
  );
}
