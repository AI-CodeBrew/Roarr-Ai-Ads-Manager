import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Button, Field, FormError } from "../components/ui";
import { api, ApiError, type Me } from "../lib/api";
import { useAuth } from "../lib/auth";
import AuthLayout from "./AuthLayout";

type SignupResult = Me | { status: "pending"; message: string; email: string };

function isPending(res: SignupResult): res is { status: "pending"; message: string; email: string } {
  return "status" in res && res.status === "pending";
}

export default function SignUpPage() {
  const { setMe } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", email: "", password: "", confirm_password: "" });
  const [errors, setErrors] = useState<Partial<Record<keyof typeof form, string>>>({});
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);
  const [pendingMsg, setPendingMsg] = useState("");

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    const next: typeof errors = {};
    if (!form.name.trim()) next.name = "Enter your name";
    if (!/^\S+@\S+\.\S+$/.test(form.email)) next.email = "Enter a valid email";
    if (form.password.length < 8) next.password = "Use at least 8 characters";
    if (form.confirm_password !== form.password) next.confirm_password = "Passwords don't match";
    setErrors(next);
    setFormError("");
    if (Object.keys(next).length) return;

    setBusy(true);
    try {
      const res = await api<SignupResult>("/auth/signup", { method: "POST", json: form });
      if (isPending(res)) {
        setPendingMsg(res.message);
        return;
      }
      setMe(res);
      navigate("/chat", { replace: true });
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Couldn't create the account. Try again.");
    } finally {
      setBusy(false);
    }
  }

  if (pendingMsg) {
    return (
      <AuthLayout
        title="Awaiting approval"
        subtitle="Your account was created, but an admin needs to approve it before you can log in."
        footer={
          <>
            Already approved?{" "}
            <Link to="/login" className="font-medium text-link underline-offset-4 hover:underline">
              Log in
            </Link>
          </>
        }
      >
        <div className="rounded-xl border border-line bg-surface px-4 py-5 text-[15px] leading-relaxed text-ink">
          {pendingMsg}
          <p className="mt-3 text-sm text-muted">We’ll unlock your workspace as soon as you’re approved.</p>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Create your account"
      subtitle="Set up your workspace in a minute — connect store and ads when you're ready."
      footer={
        <>
          Already have an account?{" "}
          <Link to="/login" className="font-medium text-link underline-offset-4 hover:underline">
            Log in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4" noValidate>
        <Field label="Name" autoComplete="name" value={form.name} onChange={set("name")} error={errors.name} autoFocus placeholder="Your name" />
        <Field label="Email" type="email" autoComplete="email" value={form.email} onChange={set("email")} error={errors.email} placeholder="you@brand.com" />
        <Field label="Password" type="password" autoComplete="new-password" value={form.password} onChange={set("password")} error={errors.password} hint="At least 8 characters" placeholder="At least 8 characters" />
        <Field label="Confirm password" type="password" autoComplete="new-password" value={form.confirm_password} onChange={set("confirm_password")} error={errors.confirm_password} placeholder="Repeat password" />
        <FormError>{formError}</FormError>
        <Button type="submit" className="mt-1 h-12 w-full text-[15px]" disabled={busy}>
          {busy ? "Creating account…" : "Create account"}
        </Button>
      </form>
    </AuthLayout>
  );
}
