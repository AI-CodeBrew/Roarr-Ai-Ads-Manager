import { AlertTriangle, Megaphone, Plug, Store } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { cardClass, SettingsPage, SettingsSection } from "../components/settings/Settings";
import { Button, Field, FormError } from "../components/ui";
import { api, ApiError, type Connector, type ConnectorHealth } from "../lib/api";
import { useAccess, useWorkspaceId } from "../lib/auth";

type MetaAccount = { id: string; name: string; business_id?: string };
type MetaBusiness = { id: string; name: string };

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
  const isMeta = connector.provider === "meta";
  const [editing, setEditing] = useState(!connected && canEdit && !isMeta);
  const [manual, setManual] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [businesses, setBusinesses] = useState<MetaBusiness[]>([]);
  const [accounts, setAccounts] = useState<MetaAccount[]>([]);
  const [selectedBusinessId, setSelectedBusinessId] = useState<string | null>(null);
  const [creatingAdAccount, setCreatingAdAccount] = useState(false);
  const [newAdName, setNewAdName] = useState("Roarr ads");
  const [newAdCurrency, setNewAdCurrency] = useState("USD");
  const [newAdTimezone, setNewAdTimezone] = useState("105");
  const ProviderIcon = connector.provider === "shopify" ? Store : isMeta ? Megaphone : Plug;

  function startEdit() {
    setValues(Object.fromEntries(connector.fields.map((f) => [f.name, f.secret ? "" : (connector.config[f.name] ?? "")])));
    setErrors({});
    setManual(true);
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
      setManual(false);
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
      setEditing(!isMeta);
      setManual(false);
      setPendingId(null);
      setBusinesses([]);
      setAccounts([]);
      setSelectedBusinessId(null);
    } finally {
      setBusy(false);
    }
  }

  function resetMetaPicker() {
    setPendingId(null);
    setBusinesses([]);
    setAccounts([]);
    setSelectedBusinessId(null);
    setCreatingAdAccount(false);
    setNewAdName("Roarr ads");
    setNewAdCurrency("USD");
    setNewAdTimezone("105");
  }

  async function createMetaAdAccount() {
    if (!pendingId) return;
    const businessId =
      selectedBusinessId && selectedBusinessId !== "__all__"
        ? selectedBusinessId
        : businesses[0]?.id;
    if (!businessId) {
      setFormError("Pick a Business portfolio first — Meta needs one to create an ad account.");
      return;
    }
    setBusy(true);
    setFormError("");
    try {
      const res = await api<{ account: MetaAccount; accounts: MetaAccount[] }>(
        `/workspaces/${ws}/connectors/meta/oauth/create-ad-account`,
        {
          method: "POST",
          json: {
            pending_id: pendingId,
            business_id: businessId,
            name: newAdName.trim() || "Roarr ads",
            currency: newAdCurrency,
            timezone_id: Number(newAdTimezone) || 1,
          },
        },
      );
      setAccounts(res.accounts);
      setCreatingAdAccount(false);
      // Connect the new account immediately.
      await finishMetaAccount(res.account.id, res.account.business_id ?? businessId);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Couldn't create ad account.");
      setBusy(false);
    }
  }

  function connectMetaPopup() {
    setFormError("");
    setBusy(true);
    resetMetaPicker();
    const width = 640;
    const height = 720;
    const left = Math.max(0, window.screenX + (window.outerWidth - width) / 2);
    const top = Math.max(0, window.screenY + (window.outerHeight - height) / 2);
    const popup = window.open(
      `/api/workspaces/${ws}/connectors/meta/oauth/start`,
      "roarr_meta_oauth",
      `popup=yes,width=${width},height=${height},left=${left},top=${top}`,
    );
    if (!popup) {
      setBusy(false);
      setFormError("Popup blocked. Allow popups for this site and try again.");
      return;
    }

    const onMessage = async (event: MessageEvent) => {
      const data = event.data as {
        source?: string;
        ok?: boolean;
        error?: string;
        connected?: boolean;
        pending_id?: string;
        businesses?: MetaBusiness[];
        accounts?: MetaAccount[];
      };
      if (event.origin !== window.location.origin || data?.source !== "roarr-meta-oauth") return;
      window.removeEventListener("message", onMessage);
      clearInterval(timer);
      setBusy(false);
      if (!data.ok) {
        setFormError(data.error || "Meta connect failed.");
        return;
      }
      if (data.connected) {
        try {
          const list = await api<Connector[]>(`/workspaces/${ws}/connectors`);
          const meta = list.find((c) => c.provider === "meta");
          if (meta) onChange(meta);
          setEditing(false);
          setManual(false);
        } catch {
          setFormError("Connected, but couldn't refresh. Reload the page.");
        }
        return;
      }
      if (data.pending_id && ((data.accounts?.length ?? 0) > 0 || (data.businesses?.length ?? 0) > 0)) {
        const biz = data.businesses ?? [];
        const accts = data.accounts ?? [];
        setPendingId(data.pending_id);
        setBusinesses(biz);
        setAccounts(accts);
        // Skip portfolio step when there is only one (or none) — go straight to ad accounts.
        setSelectedBusinessId(biz.length === 1 ? biz[0].id : biz.length === 0 ? "__all__" : null);
        return;
      }
      setFormError("Unexpected response from Meta connect.");
    };
    window.addEventListener("message", onMessage);

    const timer = window.setInterval(() => {
      if (popup.closed) {
        clearInterval(timer);
        window.removeEventListener("message", onMessage);
        setBusy(false);
      }
    }, 500);
  }

  async function finishMetaAccount(adAccountId: string, businessId?: string | null) {
    if (!pendingId) return;
    setBusy(true);
    setFormError("");
    try {
      const saved = await api<Connector>(`/workspaces/${ws}/connectors/meta/oauth/complete`, {
        method: "POST",
        json: {
          pending_id: pendingId,
          ad_account_id: adAccountId,
          ...(businessId && businessId !== "__all__" ? { business_id: businessId } : {}),
        },
      });
      onChange(saved);
      resetMetaPicker();
      setEditing(false);
      setManual(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Couldn't save ad account.");
    } finally {
      setBusy(false);
    }
  }

  const filteredAccounts =
    selectedBusinessId && selectedBusinessId !== "__all__"
      ? accounts.filter((a) => !a.business_id || a.business_id === selectedBusinessId)
      : accounts;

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

      {pendingId && (accounts.length > 0 || businesses.length > 0) ? (
        <div className="mt-5 space-y-3">
          {selectedBusinessId === null && businesses.length > 1 ? (
            <>
              <p className="text-sm text-muted">Choose a Business portfolio, or create a new one in Meta.</p>
              <ul className="divide-y divide-line overflow-hidden rounded-[10px] border border-line">
                {businesses.map((b) => (
                  <li key={b.id}>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => setSelectedBusinessId(b.id)}
                      className="flex w-full items-center justify-between gap-3 px-3.5 py-3 text-left text-sm hover:bg-hover disabled:opacity-50"
                    >
                      <span className="font-medium text-ink">{b.name}</span>
                      <span className="font-mono text-[12px] text-faint">{b.id}</span>
                    </button>
                  </li>
                ))}
              </ul>
              <a
                href="https://business.facebook.com/overview"
                target="_blank"
                rel="noreferrer"
                className="inline-flex text-sm font-medium text-link hover:underline"
              >
                Create a new Business portfolio in Meta →
              </a>
              <p className="text-[12px] text-faint">After creating one, reconnect with Meta to see it here. We don’t ask for Pages — they’re taken from the ad account.</p>
            </>
          ) : (
            <>
              <p className="text-sm text-muted">
                {businesses.length > 1 ? (
                  <>
                    Ad accounts
                    {selectedBusinessId && selectedBusinessId !== "__all__"
                      ? ` in ${businesses.find((b) => b.id === selectedBusinessId)?.name ?? "portfolio"}`
                      : ""}
                    . Pick one or create a new one. Pages are linked automatically.
                  </>
                ) : (
                  <>Choose an ad account, or create a new one. Pages linked to that account are fetched automatically.</>
                )}
              </p>
              {businesses.length > 1 ? (
                <button
                  type="button"
                  className="text-[13px] font-medium text-link hover:underline"
                  onClick={() => { setSelectedBusinessId(null); setCreatingAdAccount(false); }}
                >
                  ← Change portfolio
                </button>
              ) : null}
              {filteredAccounts.length ? (
                <ul className="divide-y divide-line overflow-hidden rounded-[10px] border border-line">
                  {filteredAccounts.map((a) => (
                    <li key={a.id}>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => finishMetaAccount(a.id, a.business_id ?? selectedBusinessId)}
                        className="flex w-full items-center justify-between gap-3 px-3.5 py-3 text-left text-sm hover:bg-hover disabled:opacity-50"
                      >
                        <span className="font-medium text-ink">{a.name}</span>
                        <span className="font-mono text-[12px] text-faint">{a.id}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted">No ad accounts in this portfolio yet. Create one below.</p>
              )}

              {creatingAdAccount ? (
                <div className="space-y-3 rounded-[10px] border border-line bg-paper p-3.5">
                  <p className="text-sm font-medium text-ink">Create ad account</p>
                  <Field label="Name" value={newAdName} onChange={(e) => setNewAdName(e.target.value)} />
                  <label className="block">
                    <span className="mb-1.5 block text-[13px] font-medium text-ink">Currency</span>
                    <select
                      className="h-11 w-full rounded-[10px] border border-line bg-surface px-3.5 text-[15px] outline-none"
                      value={newAdCurrency}
                      onChange={(e) => setNewAdCurrency(e.target.value)}
                    >
                      <option value="USD">USD</option>
                      <option value="PKR">PKR</option>
                      <option value="EUR">EUR</option>
                      <option value="GBP">GBP</option>
                      <option value="AED">AED</option>
                      <option value="INR">INR</option>
                    </select>
                  </label>
                  <label className="block">
                    <span className="mb-1.5 block text-[13px] font-medium text-ink">Timezone</span>
                    <select
                      className="h-11 w-full rounded-[10px] border border-line bg-surface px-3.5 text-[15px] outline-none"
                      value={newAdTimezone}
                      onChange={(e) => setNewAdTimezone(e.target.value)}
                    >
                      <option value="1">America/Los Angeles</option>
                      <option value="6">America/Chicago</option>
                      <option value="7">America/New York</option>
                      <option value="8">Asia/Dubai</option>
                      <option value="58">Europe/London</option>
                      <option value="71">Asia/Kolkata</option>
                      <option value="105">Asia/Karachi</option>
                    </select>
                  </label>
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" type="button" onClick={createMetaAdAccount} disabled={busy}>
                      {busy ? "Creating…" : "Create & connect"}
                    </Button>
                    <Button size="sm" type="button" variant="ghost" onClick={() => setCreatingAdAccount(false)} disabled={busy}>
                      Cancel
                    </Button>
                  </div>
                  <p className="text-[12px] text-faint">
                    Requires Business admin access. Meta limits how many ad accounts you can create via API. You’ll still need a payment method in Ads Manager for ads to deliver.
                  </p>
                </div>
              ) : (
                <Button
                  size="sm"
                  type="button"
                  variant="secondary"
                  disabled={busy || (!businesses.length && selectedBusinessId === "__all__")}
                  onClick={() => setCreatingAdAccount(true)}
                >
                  Create new ad account
                </Button>
              )}
            </>
          )}
          <FormError>{formError}</FormError>
        </div>
      ) : !connected && !canEdit ? null : connected && !editing ? (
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
            {isMeta ? (
              <Button size="sm" variant={broken ? "primary" : "secondary"} onClick={connectMetaPopup} disabled={busy}>
                {busy ? "Connecting…" : broken ? "Reconnect with Meta" : "Reconnect with Meta"}
              </Button>
            ) : null}
            <Button size="sm" variant="secondary" onClick={startEdit} disabled={busy}>
              {isMeta ? "Paste token instead" : broken ? "Paste a new token" : "Update credentials"}
            </Button>
            <Button size="sm" variant="secondary" onClick={recheck} disabled={busy}>
              {busy ? "Checking…" : "Check connection"}
            </Button>
            <Button size="sm" variant="danger" className="ml-auto" onClick={disconnect} disabled={busy}>
              Disconnect
            </Button>
          </div>
        </>
      ) : isMeta && !manual ? (
        <div className="mt-5 space-y-3">
          <p className="text-sm leading-relaxed text-muted">
            Connect with Meta. You’ll pick a Business portfolio and ad account — Pages are pulled from the ad account automatically.
          </p>
          <FormError>{formError}</FormError>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={connectMetaPopup} disabled={busy}>
              {busy ? "Waiting for Meta…" : "Connect with Meta"}
            </Button>
            <Button size="sm" type="button" variant="ghost" onClick={startEdit} disabled={busy}>
              Paste token instead
            </Button>
          </div>
        </div>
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
            <Button size="sm" type="submit" disabled={busy}>
              {busy ? "Saving…" : connected ? "Save changes" : `Connect ${connector.name}`}
            </Button>
            {isMeta ? (
              <Button size="sm" type="button" variant="ghost" onClick={() => { setManual(false); setEditing(false); }} disabled={busy}>
                Use Meta login
              </Button>
            ) : null}
            {connected ? (
              <Button size="sm" type="button" variant="ghost" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            ) : null}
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
