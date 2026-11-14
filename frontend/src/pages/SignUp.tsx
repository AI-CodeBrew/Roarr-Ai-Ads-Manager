import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Button, Field, FormError } from "../components/ui";
import { api, ApiError, type Me } from "../lib/api";
import { useAuth } from "../lib/auth";
import AuthLayout from "./AuthLayout";

export default function SignUpPage() {
  const { setMe } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", email: "", password: "", confirm_password: "" });
  const [errors, setErrors] = useState<Partial<Record<keyof typeof form, string>>>({});
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);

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
      setMe(await api<Me>("/auth/signup", { method: "POST", json: form }));
      navigate("/chat", { replace: true });
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Couldn't create the account. Try again.");
    } finally {
      setBusy(false);
    }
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
