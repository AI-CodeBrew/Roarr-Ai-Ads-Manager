import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Button, Field, FormError } from "../../components/ui";
import { api } from "../../lib/api";
import { toError, useAdminCache } from "./cache";
import type { AdminUserCard } from "./types";

export default function AdminNewUser() {
  const navigate = useNavigate();
  const cache = useAdminCache();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [credits, setCredits] = useState("500");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [createdPass, setCreatedPass] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body: { name: string; email: string; password?: string; credits_granted?: number } = { name, email };
      if (password.trim()) body.password = password.trim();
      const granted = Number.parseInt(credits, 10);
      if (!Number.isNaN(granted) && granted >= 0) body.credits_granted = granted;
      const res = await api<AdminUserCard & { password: string }>("/admin/users", { method: "POST", json: body });
      cache.afterCreate(res);
      setCreatedPass(res.password);
    } catch (err) {
      setError(toError(err));
    } finally {
      setBusy(false);
    }
  }

  if (createdPass) {
    return (
      <div className="mx-auto max-w-lg space-y-6 px-6 py-8">
        <h1 className="font-display text-2xl font-semibold tracking-[-0.02em] text-near">User created</h1>
        <div className="rounded-xl border border-line bg-paper px-4 py-4 text-sm">
          <p className="text-muted">Share these credentials once — the password is not stored in plain text.</p>
          <p className="mt-3 font-medium text-ink">{email}</p>
          <p className="mt-1 font-mono text-[15px] text-near">{createdPass}</p>
        </div>
        <div className="flex gap-2">
          <Button type="button" onClick={() => navigate("/admin/users")}>
            Go to users
          </Button>
          <Button
            type="button"
            variant="secondary"
            onClick={() => {
              setCreatedPass("");
              setName("");
              setEmail("");
              setPassword("");
            }}
          >
            Add another
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-lg space-y-6 px-6 py-8">
      <div>
        <h1 className="font-display text-2xl font-semibold tracking-[-0.02em] text-near">Add user</h1>
        <p className="mt-1 text-sm text-muted">Creates an approved account they can log into immediately.</p>
      </div>
      <form onSubmit={submit} className="space-y-4 rounded-xl border border-line bg-paper p-5 shadow-card">
        <Field label="Name" value={name} onChange={(e) => setName(e.target.value)} required autoFocus />
        <Field label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <Field
          label="Password"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          hint="Leave blank to auto-generate one"
        />
        <Field
          label="Credits"
          type="number"
          min={0}
          value={credits}
          onChange={(e) => setCredits(e.target.value)}
          hint="Starting credit allotment (merchants see credits, not dollar cost)"
        />
        <FormError>{error}</FormError>
        <div className="flex gap-2 pt-1">
          <Button type="submit" disabled={busy}>
            {busy ? "Creating…" : "Create user"}
          </Button>
          <Link to="/admin/users" className="inline-flex h-10 items-center px-3 text-sm font-medium text-muted hover:text-ink">
            Cancel
          </Link>
        </div>
      </form>
    </div>
  );
}
