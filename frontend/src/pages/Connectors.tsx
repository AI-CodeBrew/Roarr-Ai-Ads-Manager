import { AlertTriangle, Megaphone, Plug, Store } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { cardClass, SettingsPage, SettingsSection } from "../components/settings/Settings";
import { Button, Field, FormError } from "../components/ui";
import { api, ApiError, type Connector, type ConnectorHealth } from "../lib/api";
import { useAccess, useWorkspaceId } from "../lib/auth";

export default function ConnectorsPage() {
  const ws = useWorkspaceId();
  const [connectors, setConnectors] = useState<Connector[] | null>(null);
  const canEdit = useAccess().can("integrations", "write");

  useEffect(() => {
    api<Connector[]>(`/workspaces/${ws}/connectors`).then(setConnectors).catch(console.error);
  }, [ws]);

  const replace = (c: Connector) => setConnectors((list) => list?.map((x) => (x.provider === c.provider ? c : x)) ?? null);

  return (
    <SettingsPage title="Integrations" description="Connect your store and ad account. Credentials are saved to this workspace and never shown to the agent.">
      <SettingsSection heading={connectors ? `${connectors.filter((c) => c.status === "connected").length} of ${connectors.length} connected` : "Accounts"}>
        {connectors === null ? <p className="text-sm text-faint">Loading…</p> : null}
        {connectors?.map((c) => <ConnectorCard key={c.provider} ws={ws} connector={c} onChange={replace} canEdit={canEdit} />)}
        {canEdit ? null : <p className="text-[13px] text-muted">You have view-only access to integrations. Ask a workspace admin to change them.</p>}
      </SettingsSection>
    </SettingsPage>
  );
}

const STATUS_LABEL: Record<Connector["status"], string> = {
  connected: "Connected",
  needs_reconnect: "Needs reconnect",
  disconnected: "Not connected",
};

function ConnectorCard({ ws, connector, onChange, canEdit }: { ws: string; connector: Connector; onChange: (c: Connector) => void; canEdit: boolean }) {
  const connected = connector.status !== "disconnected";
  const broken = connector.status === "needs_reconnect";
  const health = connector.health ?? undefined;
  const [editing, setEditing] = useState(!connected && canEdit);
  const [values, setValues] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);
  const ProviderIcon = connector.provider === "shopify" ? Store : connector.provider === "meta" ? Megaphone : Plug;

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

  async function recheck() {
    setBusy(true);
    setFormError("");
    try {
      onChange(await api<Connector>(`/workspaces/${ws}/connectors/${connector.provider}/check`, { method: "POST" }));
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Couldn't check. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function disconnect() {
    setBusy(true);
    try {
      await api(`/workspaces/${ws}/connectors/${connector.provider}`, { method: "DELETE" });
      onChange({ ...connector, status: "disconnected", config: {}, health: null, secret_hints: {}, updated_at: null });
      setValues({});
      setEditing(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className={`min-w-0 ${cardClass} p-5`}>
      <div className="flex items-start gap-3.5">
        <span className="grid size-10 shrink-0 place-items-center rounded-[10px] bg-wash text-link">
          <ProviderIcon className="size-5" />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="text-[15px] font-semibold tracking-[-0.01em]">{connector.name}</h2>
          <p className="mt-0.5 text-[13px] leading-relaxed text-muted">{connector.description}</p>
        </div>
        <span
          className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] font-medium ${
            broken ? "bg-danger-soft text-danger" : connected ? "bg-success-soft text-green" : "bg-stone text-muted"
          }`}
        >
          <span className={`size-1.5 rounded-full ${broken ? "bg-danger" : connected ? "bg-success" : "bg-faint"}`} />
          {STATUS_LABEL[connector.status]}
        </span>
      </div>

      {!connected && !canEdit ? null : connected && !editing ? (
        <>
          <dl className="mt-5 divide-y divide-line rounded-[10px] border border-line bg-paper text-sm">
            {connector.fields.map((f) => (
              <div key={f.name} className="flex items-center justify-between gap-4 px-3.5 py-2.5">
                <dt className="shrink-0 text-muted">{f.label}</dt>
                <dd className="truncate font-mono text-[12.5px]">
                  {f.secret ? connector.secret_hints[f.name] : connector.config[f.name]}
                </dd>
              </div>
            ))}
          </dl>
          <HealthNotes health={health} broken={broken} />
          <FormError>{formError}</FormError>
          <div className={`mt-5 flex flex-wrap items-center gap-2 ${canEdit ? "" : "hidden"}`}>
            <Button size="sm" variant={broken ? "primary" : "secondary"} onClick={startEdit} disabled={busy}>{broken ? "Paste a new token" : "Update credentials"}</Button>
            <Button size="sm" variant="secondary" onClick={recheck} disabled={busy}>{busy ? "Checking…" : "Check connection"}</Button>
            <Button size="sm" variant="danger" className="ml-auto" onClick={disconnect} disabled={busy}>Disconnect</Button>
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
            {connected ? <Button size="sm" type="button" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button> : null}
          </div>
        </form>
      )}
    </section>
  );
}

function HealthNotes({ health, broken }: { health?: ConnectorHealth; broken: boolean }) {
  const warnings = health?.warnings ?? [];
  const checked = health?.checked_at ? new Date(health.checked_at).toLocaleString() : null;
  if (!broken && !warnings.length && !checked) return null;
  return (
    <div className="mt-4 space-y-2.5">
      {broken ? (
        <p className="rounded-[10px] border border-danger/25 bg-danger-soft px-3.5 py-2.5 text-sm text-danger">
          {health?.error ?? "The platform rejected this token (expired, revoked or the password changed). Paste a new one to reconnect."}
        </p>
      ) : null}
      {warnings.length ? (
        <ul className="space-y-1.5 rounded-[10px] border border-warn/30 bg-warn-soft px-3.5 py-2.5 text-sm text-ink">
          {warnings.map((w) => (
            <li key={w} className="flex gap-2">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warn" />
              <span>{w}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {checked ? (
        <p className="text-xs text-faint">
          Checked {checked}
          {health?.token_name ? ` · token of ${health.token_name}` : ""}
          {health?.account_name ? ` · ${health.account_name}` : ""}
        </p>
      ) : null}
    </div>
  );
}
