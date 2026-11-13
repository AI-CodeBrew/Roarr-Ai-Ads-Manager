import { useState, type FormEvent } from "react";
import { api, ApiError, type Me } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { inputClass, SaveButton, SettingsPage, SettingsRow, SettingsSection, Value, type SaveState } from "../../components/settings/Settings";

export default function GeneralSettings() {
  const { me, setMe } = useAuth();
  const [name, setName] = useState(me?.user.name ?? "");
  const [state, setState] = useState<SaveState>("idle");
  const [error, setError] = useState("");
  const changed = name.trim() !== (me?.user.name ?? "") && !!name.trim();

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!changed) return;
    setState("saving");
    setError("");
    try {
      setMe(await api<Me>("/me", { method: "PATCH", json: { name } }));
      setState("saved");
      window.setTimeout(() => setState("idle"), 1500);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't save");
      setState("error");
    }
  }

  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [pwState, setPwState] = useState<SaveState>("idle");
  const [pwError, setPwError] = useState("");

  async function changePassword(e: FormEvent) {
    e.preventDefault();
    setPwState("saving");
    setPwError("");
    try {
      await api("/me/password", { method: "POST", json: { current_password: current, new_password: next } });
      setCurrent("");
      setNext("");
      setPwState("saved");
    } catch (err) {
      setPwError(err instanceof ApiError ? err.message : "Couldn't change the password");
      setPwState("error");
    }
  }

  return (
    <SettingsPage title="Profile" description="Your account on FynkTech.">
      <SettingsSection heading="Personal details">
        <SettingsRow
          title="Name"
          description={error || "How you appear to teammates in this workspace."}
          stacked
          action={
            <form onSubmit={save} className="flex w-full gap-2">
              <input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} aria-label="Name" className={inputClass} />
              <SaveButton state={state} disabled={!changed} />
            </form>
          }
        />
        <SettingsRow title="Email" description="You sign in with this address." action={<Value>{me?.user.email}</Value>} />
      </SettingsSection>
      <SettingsSection heading="Security">
        <SettingsRow
          title="Password"
          description={
            pwState === "saved" ? (
              <span className="text-success">Password changed. Other devices were signed out.</span>
            ) : pwError ? (
              <span className="text-danger">{pwError}</span>
            ) : (
              "Use at least 8 characters. Changing it signs you out on other devices."
            )
          }
          stacked
          action={
            <form onSubmit={changePassword} className="flex w-full flex-wrap gap-2">
              <input
                type="password"
                autoComplete="current-password"
                placeholder="Current password"
                aria-label="Current password"
                value={current}
                onChange={(e) => setCurrent(e.target.value)}
                className={`${inputClass} basis-40`}
              />
              <input
                type="password"
                autoComplete="new-password"
                placeholder="New password"
                aria-label="New password"
                value={next}
                onChange={(e) => setNext(e.target.value)}
                className={`${inputClass} basis-40`}
              />
              <SaveButton state={pwState === "saved" ? "idle" : pwState} disabled={!current || next.length < 8} />
            </form>
          }
        />
      </SettingsSection>
    </SettingsPage>
  );
}
