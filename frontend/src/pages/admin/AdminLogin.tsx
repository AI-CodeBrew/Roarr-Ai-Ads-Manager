import { Shield } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Button, Field, FormError, Logo } from "../../components/ui";
import { api, ApiError } from "../../lib/api";

export default function AdminLogin({ onSuccess }: { onSuccess: (email: string) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await api<{ email: string }>("/admin/login", { method: "POST", json: { email, password } });
      onSuccess(res.email);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't log in");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-full items-center justify-center bg-canvas px-5 py-12">
      <div className="w-full max-w-[400px]">
        <div className="mb-8 flex items-center gap-2.5">
          <Logo />
          <span className="h-5 w-px bg-line" aria-hidden />
          <span className="flex items-center gap-1.5 text-sm font-medium text-muted">
            <Shield className="size-3.5" /> Admin
          </span>
        </div>
        <h1 className="font-display text-[30px] leading-tight font-semibold tracking-[-0.025em] text-near">
          Admin sign in
        </h1>
        <p className="mt-2 text-[15px] text-muted">Manage signups, users, and usage.</p>
        <form onSubmit={submit} className="mt-8 space-y-4">
          <Field label="Email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus required />
          <Field label="Password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          <FormError>{error}</FormError>
          <Button type="submit" className="mt-1 h-12 w-full text-[15px]" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </Button>
        </form>
        <p className="mt-7 text-sm text-muted">
          Looking for the product?{" "}
          <Link to="/login" className="font-medium text-link underline-offset-4 hover:underline">
            Merchant login
          </Link>
        </p>
      </div>
    </div>
  );
}
