import { CheckCircle2, Circle } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { SettingsPage, SettingsSection } from "../components/settings/Settings";
import { Button, Field, FormError } from "../components/ui";
import { api, ApiError, type Connector } from "../lib/api";
import { useWorkspaceId } from "../lib/auth";

export default function ConnectorsPage() {
  const ws = useWorkspaceId();
  const [connectors, setConnectors] = useState<Connector[] | null>(null);

  useEffect(() => {
    api<Connector[]>(`/workspaces/${ws}/connectors`).then(setConnectors).catch(console.error);
  }, [ws]);

  const replace = (c: Connector) => setConnectors((list) => list?.map((x) => (x.provider === c.provider ? c : x)) ?? null);

  return (
    <SettingsPage title="Connectors" description="Credentials for your store and ad account. They're saved to this workspace and never shown to the agent.">
      <SettingsSection heading="Accounts">
        {connectors?.map((c) => <ConnectorCard key={c.provider} ws={ws} connector={c} onChange={replace} />)}
      </SettingsSection>
    </SettingsPage>
  );
}

function ConnectorCard({ ws, connector, onChange }: { ws: string; connector: Connector; onChange: (c: Connector) => void }) {
  const connected = connector.status === "connected";
  const [editing, setEditing] = useState(!connected);
  const [values, setValues] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);

  function startEdit() {
    setValues(Object.fromEntries(connector.fields.map((f) => [f.name, f.secret ? "" : (connector.config[f.name] ?? "")])));
    setErrors({});
    setEditing(true);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    const missing = Object.fromEntries(connector.fields.filter((f) => !values[f.name]?.trim()).map((f) => [f.name, "Required"]));
    setErrors(missing);
    setFormError("");
    if (Object.keys(missing).length) return;
    setBusy(true);
    try {
      const saved = await api<Connector>(`/workspaces/${ws}/connectors/${connector.provider}`, { method: "PUT", json: values });
      onChange(saved);
      setEditing(false);
      setValues({});
    } catch (err) {
      const fields = (err instanceof ApiError && (err.detail as { fields?: Record<string, string> })?.fields) || null;
      if (fields) setErrors(fields);
      else setFormError(err instanceof Error ? err.message : "Couldn't save. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function disconnect() {
    setBusy(true);
    try {
      await api(`/workspaces/${ws}/connectors/${connector.provider}`, { method: "DELETE" });
      onChange({ ...connector, status: "disconnected", config: {}, secret_hints: {}, updated_at: null });
      setValues({});
      setEditing(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="min-w-0 rounded-xl border border-hairline bg-canvas p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-medium">{connector.name}</h2>
          <p className="mt-1 text-sm text-muted">{connector.description}</p>
        </div>
        <span
          className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[11px] tracking-[0.06em] uppercase ${
            connected ? "border-coral text-ink" : "border-hairline bg-canvas text-faint"
          }`}
        >
          {connected ? <CheckCircle2 className="size-3.5" /> : <Circle className="size-3.5" />}
          {connected ? "Connected" : "Not connected"}
        </span>
      </div>

      {connected && !editing ? (
        <>
          <dl className="mt-5 space-y-2.5 text-sm">
            {connector.fields.map((f) => (
              <div key={f.name} className="flex justify-between gap-4">
                <dt className="text-muted">{f.label}</dt>
                <dd className="truncate font-mono text-[13px]">
                  {f.secret ? connector.secret_hints[f.name] : connector.config[f.name]}
                </dd>
              </div>
            ))}
          </dl>
          <div className="mt-5 flex flex-wrap gap-2 border-t border-hairline/80 pt-5">
            <Button size="sm" variant="secondary" onClick={startEdit} disabled={busy}>Update credentials</Button>
            <Button size="sm" variant="danger" onClick={disconnect} disabled={busy}>Disconnect</Button>
          </div>
        </>
      ) : (
        <form onSubmit={save} className="mt-5 space-y-3.5" noValidate>
          {connector.fields.map((f) => (
            <Field
              key={f.name}
              label={f.label}
              type={f.secret ? "password" : "text"}
              autoComplete="off"
              placeholder={f.placeholder}
              value={values[f.name] ?? ""}
              onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))}
              error={errors[f.name]}
              hint={f.secret && connected ? `Saved ${connector.secret_hints[f.name]}. Enter it again to update.` : undefined}
            />
          ))}
          <FormError>{formError}</FormError>
          <div className="flex flex-wrap gap-2 pt-1">
            <Button size="sm" type="submit" disabled={busy}>{busy ? "Saving…" : connected ? "Save changes" : `Connect ${connector.name}`}</Button>
            {connected ? <Button type="button" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button> : null}
          </div>
        </form>
      )}
    </section>
  );
}
