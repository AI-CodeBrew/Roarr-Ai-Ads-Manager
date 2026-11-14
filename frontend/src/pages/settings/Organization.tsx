import { Check, Pencil, Plus, X } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { NewWorkspaceDialog } from "../../components/AccountMenu";
import { quietButton, inputClass, RoleBadge, SaveButton, SettingsPage, SettingsRow, SettingsSection, Value, type SaveState } from "../../components/settings/Settings";
import { api, ApiError, type OrganizationDetail } from "../../lib/api";
import { switchWorkspace, useActiveWorkspace, useAuth } from "../../lib/auth";
import { formatDate } from "../../lib/format";

const MANAGERS = ["owner", "admin"];

function WorkspaceRow({
  ws,
  current,
  canRename,
  onRenamed,
}: {
  ws: OrganizationDetail["workspaces"][number];
  current: boolean;
  canRename: boolean;
  onRenamed: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(ws.name);
  const [error, setError] = useState("");

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || name.trim() === ws.name) return setEditing(false);
    try {
      await api(`/workspaces/${ws.id}`, { method: "PATCH", json: { name } });
      setEditing(false);
      onRenamed();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't rename");
    }
  }

  return (
    <div className={`flex items-center gap-3 rounded-xl border bg-canvas px-5 py-3.5 shadow-card ${current ? "border-agent/50" : "border-line"}`}>
      {editing ? (
        <form onSubmit={save} className="flex min-w-0 flex-1 items-center gap-2">
          <input autoFocus value={name} onChange={(e) => setName(e.target.value)} maxLength={200} aria-label="Workspace name" className={inputClass} />
          <button type="submit" aria-label="Save name" className="grid size-7 place-items-center rounded-lg text-muted hover:bg-hover hover:text-ink">
            <Check className="size-4" />
          </button>
          <button type="button" onClick={() => setEditing(false)} aria-label="Cancel" className="grid size-7 place-items-center rounded-lg text-muted hover:bg-hover hover:text-ink">
            <X className="size-4" />
          </button>
        </form>
      ) : (
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold tracking-[-0.01em]">
            {ws.name}
            {current ? <span className="ml-2 rounded-full bg-wash px-2 py-0.5 text-[11px] font-medium text-link">Current</span> : null}
          </p>
          <p className="mt-0.5 text-[13px] text-muted">
            {ws.member_count ?? 1} {ws.member_count === 1 ? "member" : "members"} · created {formatDate(ws.created_at)}
          </p>
          {error ? <p className="text-xs text-danger">{error}</p> : null}
        </div>
      )}
      {!editing && canRename ? (
        <button type="button" onClick={() => setEditing(true)} aria-label={`Rename ${ws.name}`} title="Rename" className="grid size-7 place-items-center rounded-lg text-muted hover:bg-hover hover:text-ink">
          <Pencil className="size-3.5" />
        </button>
      ) : null}
      {!editing && !current && ws.role ? (
        <button type="button" onClick={() => switchWorkspace(ws.id)} className={`${quietButton} border border-line`}>
          Switch
        </button>
      ) : null}
    </div>
  );
}

export default function OrganizationSettings() {
  const active = useActiveWorkspace();
  const { refresh } = useAuth();
  const [org, setOrg] = useState<OrganizationDetail | null>(null);
  const [name, setName] = useState("");
  const [state, setState] = useState<SaveState>("idle");
  const [creating, setCreating] = useState(false);

  const load = useCallback(() => {
    api<OrganizationDetail>(`/organizations/${active.organization_id}`).then((o) => {
      setOrg(o);
      setName(o.name);
    });
  }, [active.organization_id]);
  useEffect(load, [load]);

  const manager = MANAGERS.includes(org?.role ?? "");
  const changed = !!org && name.trim() !== org.name && !!name.trim();

  async function saveName(e: FormEvent) {
    e.preventDefault();
    if (!changed) return;
    setState("saving");
    try {
      await api(`/organizations/${active.organization_id}`, { method: "PATCH", json: { name } });
      await refresh();
      load();
      setState("saved");
      window.setTimeout(() => setState("idle"), 1500);
    } catch {
      setState("error");
    }
  }

  return (
    <SettingsPage title="Organization" description="Your company on Roarr AI. Each workspace is a separate store or brand.">
      <SettingsSection heading="Organization">
        <SettingsRow
          title="Name"
          description="Shown in the workspace menu."
          stacked={manager}
          action={
            manager ? (
              <form onSubmit={saveName} className="flex w-full gap-2">
                <input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} aria-label="Organization name" className={inputClass} />
                <SaveButton state={state} disabled={!changed} />
              </form>
            ) : (
              <Value>{org?.name}</Value>
            )
          }
        />
        <SettingsRow title="Your role" action={org ? <RoleBadge role={org.role} /> : null} />
        <SettingsRow title="Created" action={<Value>{formatDate(org?.created_at)}</Value>} />
      </SettingsSection>

      <SettingsSection
        heading="Workspaces"
        action={
          manager ? (
            <button type="button" onClick={() => setCreating(true)} className="inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 text-[13px] font-medium text-link transition-colors hover:bg-wash">
              <Plus className="size-3.5" /> Add workspace
            </button>
          ) : null
        }
      >
        {org?.workspaces.map((ws) => (
          <WorkspaceRow
            key={ws.id}
            ws={ws}
            current={ws.id === active.id}
            canRename={MANAGERS.includes(ws.role ?? "")}
            onRenamed={() => {
              load();
              void refresh();
            }}
          />
        ))}
      </SettingsSection>
      {creating ? <NewWorkspaceDialog organizationId={active.organization_id} onClose={() => setCreating(false)} /> : null}
    </SettingsPage>
  );
}
