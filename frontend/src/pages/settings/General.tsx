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

  return (
    <SettingsPage title="General" description="Your profile on Roarr AI.">
      <SettingsSection heading="Profile">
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
    </SettingsPage>
  );
}
