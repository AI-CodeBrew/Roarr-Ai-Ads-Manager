import { Check, Copy, Eye, EyeOff, KeyRound, MoreHorizontal, Power, RefreshCw, ShieldCheck, Trash2, UserPlus } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { cardClass, SettingsPage, SettingsSection } from "../../components/settings/Settings";
import { Button, Dialog, Field, FormError } from "../../components/ui";
import { api, ApiError, type AccessArea, type AccessLevel, type Member, type Permissions } from "../../lib/api";
import { useAccess, useActiveWorkspace, useAuth } from "../../lib/auth";
import { formatDate } from "../../lib/format";

// ---- access: roles are presets; "custom" opens every area (mirrors backend services/permissions.py)

type Choice = "admin" | "member" | "viewer" | "custom";

const FULL: Permissions = { chat: "write", approvals: "write", integrations: "write", knowledge: "write", usage: "read" };
const PRESETS: Record<Exclude<Choice, "custom">, Permissions> = {
  admin: FULL,
  member: { chat: "write", approvals: "write", integrations: "read", knowledge: "write", usage: "read" },
  viewer: { chat: "read", approvals: "none", integrations: "read", knowledge: "read", usage: "read" },
};

const CHOICES: { id: Choice; label: string; text: string }[] = [
  { id: "admin", label: "Admin", text: "Full access to everything, and can manage the team." },
  { id: "member", label: "Editor", text: "Chats with the agent, approves changes, edits knowledge. Sees integrations and usage." },
  { id: "viewer", label: "Viewer", text: "Read only. Sees chats, integrations, knowledge and usage; can't change anything." },
  { id: "custom", label: "Custom", text: "Choose what they can see and change, area by area." },
];

const LEVEL_NAME: Record<AccessLevel, string> = { none: "No access", read: "View", write: "Edit" };
const AREAS: { id: AccessArea; label: string; text: string; levels: AccessLevel[]; names?: Partial<Record<AccessLevel, string>> }[] = [
  { id: "chat", label: "Chats", text: "Conversations with the agent", levels: ["none", "read", "write"] },
  {
    id: "approvals",
    label: "Approve changes",
    text: "Changes to the store and ad account",
    levels: ["none", "write"],
    names: { none: "Not allowed", write: "Allowed" },
  },
  { id: "integrations", label: "Integrations", text: "Store and ad account connections", levels: ["none", "read", "write"] },
  { id: "knowledge", label: "Knowledge", text: "Store profile and agent notes", levels: ["none", "read", "write"] },
  { id: "usage", label: "Usage & costs", text: "Spend and run figures", levels: ["none", "read"] },
];

interface Access {
  choice: Choice;
  permissions: Permissions;
}

const accessOf = (m: Member): Access =>
  m.role === "admin" ? { choice: "admin", permissions: FULL } : { choice: m.custom ? "custom" : (m.role as Choice), permissions: m.permissions };

/** What the API takes: a role, plus the per-area access when it's custom. */
const accessPayload = (a: Access) => (a.choice === "custom" ? { role: "member", permissions: a.permissions } : { role: a.choice });

const roleLabel = (m: Member) =>
  m.role === "owner" ? "Owner" : m.role === "admin" ? "Admin" : m.custom ? "Custom" : m.role === "viewer" ? "Viewer" : "Editor";

function AccessBadge({ member }: { member: Member }) {
  const tone =
    member.role === "owner"
      ? "bg-near text-white"
      : member.role === "admin"
        ? "bg-wash text-link"
        : member.custom
          ? "bg-warn-soft text-warn"
          : "bg-stone text-muted";
  return <span className={`rounded-full px-2.5 py-0.5 text-[11.5px] font-medium ${tone}`}>{roleLabel(member)}</span>;
}

/** Role cards, and the area-by-area grid when "Custom" is picked. */
function AccessPicker({ value, onChange, allowAdmin }: { value: Access; onChange: (a: Access) => void; allowAdmin: boolean }) {
  return (
    <fieldset>
      <legend className="mb-2 block text-[13px] font-medium text-ink">Access</legend>
      <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Access">
        {CHOICES.filter((c) => allowAdmin || c.id !== "admin").map((c) => {
          const on = value.choice === c.id;
          return (
            <button
              key={c.id}
              type="button"
              role="radio"
              aria-checked={on}
              onClick={() =>
                // Custom starts from what they had, so one area can be changed without redoing the rest.
                onChange({ choice: c.id, permissions: c.id === "custom" ? value.permissions : PRESETS[c.id] })
              }
              className={`rounded-xl border p-3 text-left transition-colors ${
                on ? "border-agent bg-wash/60 ring-2 ring-agent/20" : "border-line bg-canvas hover:border-agent/50"
              }`}
            >
              <span className="flex items-center justify-between gap-2">
                <span className="text-[13.5px] font-semibold tracking-[-0.01em]">{c.label}</span>
                <span className={`grid size-4 shrink-0 place-items-center rounded-full border ${on ? "border-agent bg-agent text-white" : "border-line"}`}>
                  {on ? <Check className="size-2.5" strokeWidth={3.5} /> : null}
                </span>
              </span>
              <span className="mt-1 block text-[12.5px] leading-snug text-muted">{c.text}</span>
            </button>
          );
        })}
      </div>

      {value.choice === "custom" ? (
        <div className="mt-3 divide-y divide-line rounded-xl border border-line bg-paper">
          {AREAS.map((area) => (
            <div key={area.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-3.5 py-2.5">
              <div className="min-w-0">
                <p className="text-[13px] font-medium">{area.label}</p>
                <p className="text-[12px] text-muted">{area.text}</p>
              </div>
              <div className="flex shrink-0 rounded-lg border border-line bg-canvas p-0.5" role="radiogroup" aria-label={area.label}>
                {area.levels.map((level) => {
                  const on = value.permissions[area.id] === level;
                  return (
                    <button
                      key={level}
                      type="button"
                      role="radio"
                      aria-checked={on}
                      onClick={() => onChange({ choice: "custom", permissions: { ...value.permissions, [area.id]: level } })}
                      className={`h-7 rounded-md px-2.5 text-[12.5px] font-medium transition-colors ${
                        on ? (level === "none" ? "bg-stone text-ink" : "bg-near text-white") : "text-muted hover:text-ink"
                      }`}
                    >
                      {area.names?.[level] ?? LEVEL_NAME[level]}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      ) : null}
    </fieldset>
  );
}

// ---- passwords: typed or generated, shown on demand, copyable to hand over

function generatePassword(): string {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789";
  const bytes = crypto.getRandomValues(new Uint32Array(14));
  return Array.from(bytes, (b) => chars[b % chars.length]).join("");
}

function PasswordField({ label, value, onChange, error }: { label: string; value: string; onChange: (v: string) => void; error?: string }) {
  const [shown, setShown] = useState(false);
  const [copied, setCopied] = useState(false);
  const icon = "grid size-8 place-items-center rounded-lg text-muted hover:bg-hover hover:text-ink disabled:opacity-40";
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between">
        <label htmlFor="member-password" className="text-[13px] font-medium text-ink">
          {label}
        </label>
        <button
          type="button"
          onClick={() => {
            onChange(generatePassword());
            setShown(true);
          }}
          className="flex items-center gap-1 text-[12.5px] font-medium text-link underline-offset-4 hover:underline"
        >
          <RefreshCw className="size-3" /> Generate
        </button>
      </div>
      <div
        className={`flex h-11 items-center rounded-[10px] border bg-surface pr-1.5 focus-within:ring-4 ${
          error ? "border-danger focus-within:ring-danger/15" : "border-line focus-within:border-focus focus-within:ring-focus/15"
        }`}
      >
        <input
          id="member-password"
          type={shown ? "text" : "password"}
          autoComplete="new-password"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className={`h-full min-w-0 flex-1 bg-transparent px-3.5 text-[15px] outline-none focus-visible:outline-none ${shown ? "font-mono text-[14px]" : ""}`}
        />
        <button type="button" onClick={() => setShown((s) => !s)} className={icon} aria-label={shown ? "Hide password" : "Show password"} title={shown ? "Hide" : "Show"}>
          {shown ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
        </button>
        <button
          type="button"
          disabled={!value}
          onClick={() => {
            void navigator.clipboard.writeText(value).then(() => {
              setCopied(true);
              window.setTimeout(() => setCopied(false), 1500);
            });
          }}
          className={icon}
          aria-label="Copy password"
          title={copied ? "Copied" : "Copy"}
        >
          {copied ? <Check className="size-4 text-success" /> : <Copy className="size-4" />}
        </button>
      </div>
      <p className={`mt-1.5 text-[13px] ${error ? "text-danger" : "text-faint"}`}>
        {error ?? "At least 8 characters. Share it with them privately; they can change it under Profile."}
      </p>
    </div>
  );
}

const message = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback);

function DialogActions({ children }: { children: ReactNode }) {
  return <div className="mt-6 flex justify-end gap-2">{children}</div>;
}

function AddMemberDialog({ ws, allowAdmin, onDone, onClose }: { ws: string; allowAdmin: boolean; onDone: () => void; onClose: () => void }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [access, setAccess] = useState<Access>({ choice: "member", permissions: PRESETS.member });
  const [errors, setErrors] = useState<{ name?: string; email?: string; password?: string }>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const next: typeof errors = {};
    if (!name.trim()) next.name = "Enter their name";
    if (!/^\S+@\S+\.\S+$/.test(email)) next.email = "Enter a valid email";
    if (password.length < 8) next.password = "Use at least 8 characters";
    setErrors(next);
    setError("");
    if (Object.keys(next).length) return;
    setBusy(true);
    try {
      await api(`/workspaces/${ws}/members`, { method: "POST", json: { name, email, password, ...accessPayload(access) } });
      onDone();
    } catch (err) {
      setError(message(err, "Couldn't add them. Try again."));
      setBusy(false);
    }
  }

  return (
    <Dialog wide title="Add a team member" description="They get their own login, so you never share yours." onClose={onClose}>
      <form onSubmit={submit} className="space-y-4" noValidate>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} error={errors.name} autoFocus />
          <Field label="Email" type="email" autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} error={errors.email} />
        </div>
        <PasswordField label="Password" value={password} onChange={setPassword} error={errors.password} />
        <AccessPicker value={access} onChange={setAccess} allowAdmin={allowAdmin} />
        <FormError>{error}</FormError>
        <DialogActions>
          <Button type="button" size="sm" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" size="sm" disabled={busy}>
            {busy ? "Adding…" : "Add member"}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}

function EditAccessDialog({ ws, member, allowAdmin, onDone, onClose }: { ws: string; member: Member; allowAdmin: boolean; onDone: () => void; onClose: () => void }) {
  const [name, setName] = useState(member.name);
  const [access, setAccess] = useState<Access>(() => accessOf(member));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError("Enter their name");
    setBusy(true);
    setError("");
    try {
      const rename = member.can_manage_account && name.trim() !== member.name ? { name } : {};
      await api(`/workspaces/${ws}/members/${member.id}`, { method: "PATCH", json: { ...rename, ...accessPayload(access) } });
      onDone();
    } catch (err) {
      setError(message(err, "Couldn't save. Try again."));
      setBusy(false);
    }
  }

  return (
    <Dialog wide title={`Edit ${member.name}`} description={member.email} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4" noValidate>
        {member.can_manage_account ? <Field label="Name" autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} /> : null}
        <AccessPicker value={access} onChange={setAccess} allowAdmin={allowAdmin} />
        <FormError>{error}</FormError>
        <DialogActions>
          <Button type="button" size="sm" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" size="sm" disabled={busy}>
            {busy ? "Saving…" : "Save changes"}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}

function ResetPasswordDialog({ ws, member, onDone, onClose }: { ws: string; member: Member; onDone: () => void; onClose: () => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (password.length < 8) return setError("Use at least 8 characters");
    setBusy(true);
    try {
      await api(`/workspaces/${ws}/members/${member.id}/password`, { method: "POST", json: { password } });
      onDone();
    } catch (err) {
      setError(message(err, "Couldn't change the password. Try again."));
      setBusy(false);
    }
  }

  return (
    <Dialog title="Reset password" description={`Set a new password for ${member.name}. They're signed out everywhere and use the new one next time.`} onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <PasswordField label="New password" value={password} onChange={setPassword} error={error || undefined} />
        <DialogActions>
          <Button type="button" size="sm" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" size="sm" disabled={busy}>
            {busy ? "Saving…" : "Set password"}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}

function RemoveDialog({ ws, wsName, member, onDone, onClose }: { ws: string; wsName: string; member: Member; onDone: () => void; onClose: () => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function remove() {
    setBusy(true);
    try {
      await api(`/workspaces/${ws}/members/${member.id}`, { method: "DELETE" });
      onDone();
    } catch (err) {
      setError(message(err, "Couldn't remove them. Try again."));
      setBusy(false);
    }
  }
  return (
    <Dialog
      title={`Remove ${member.name}?`}
      description={
        member.managed
          ? `They lose access to ${wsName} and their login is deleted. Chats they started stay in the workspace. This can't be undone.`
          : `They lose access to ${wsName}. Their own account stays as it is. Chats they started stay in the workspace.`
      }
      onClose={onClose}
    >
      <FormError>{error}</FormError>
      <DialogActions>
        <Button type="button" size="sm" variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="button" size="sm" variant="danger" onClick={() => void remove()} disabled={busy}>
          {busy ? "Removing…" : "Remove member"}
        </Button>
      </DialogActions>
    </Dialog>
  );
}

type Action = "edit" | "password" | "remove";

/** The "…" menu on a member's row: only what you're allowed to do with them. */
function MemberMenu({ member, busy, onAction, onToggleActive }: { member: Member; busy: boolean; onAction: (a: Action) => void; onToggleActive: () => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  const item = "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[13px] hover:bg-hover";
  const pick = (fn: () => void) => () => {
    setOpen(false);
    fn();
  };
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        disabled={busy}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Manage ${member.name}`}
        title="Manage"
        className={`grid size-8 place-items-center rounded-lg text-muted hover:bg-hover hover:text-ink disabled:opacity-50 ${open ? "bg-hover text-ink" : ""}`}
      >
        <MoreHorizontal className="size-4" />
      </button>
      {open ? (
        <div role="menu" className="rise-in absolute top-full right-0 z-20 mt-1 w-52 rounded-xl border border-line bg-canvas p-1 shadow-pop">
          <button type="button" role="menuitem" className={item} onClick={pick(() => onAction("edit"))}>
            <ShieldCheck className="size-4 text-muted" /> Edit access
          </button>
          {member.can_manage_account ? (
            <>
              <button type="button" role="menuitem" className={item} onClick={pick(() => onAction("password"))}>
                <KeyRound className="size-4 text-muted" /> Reset password
              </button>
              <button type="button" role="menuitem" className={item} onClick={pick(onToggleActive)}>
                <Power className="size-4 text-muted" /> {member.active ? "Deactivate" : "Reactivate"}
              </button>
            </>
          ) : null}
          <div className="mx-2 my-1 border-t border-line" />
          <button type="button" role="menuitem" className={`${item} text-danger hover:bg-danger-soft`} onClick={pick(() => onAction("remove"))}>
            <Trash2 className="size-4" /> Remove
          </button>
        </div>
      ) : null}
    </div>
  );
}

export default function MembersSettings() {
  const ws = useActiveWorkspace();
  const { manager, role } = useAccess();
  const { me } = useAuth();
  const [members, setMembers] = useState<Member[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [dialog, setDialog] = useState<{ action: Action; member: Member } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Member[]>(`/workspaces/${ws.id}/members`)
      .then(setMembers)
      .catch(() => setMembers([]));
  }, [ws.id]);
  useEffect(load, [load]);

  const done = () => {
    setAdding(false);
    setDialog(null);
    load();
  };

  async function toggleActive(m: Member) {
    setBusyId(m.id);
    setError("");
    try {
      const saved = await api<Member>(`/workspaces/${ws.id}/members/${m.id}`, { method: "PATCH", json: { active: !m.active } });
      setMembers((list) => list?.map((x) => (x.id === saved.id ? saved : x)) ?? null);
    } catch (err) {
      setError(message(err, "Couldn't update them. Try again."));
    } finally {
      setBusyId(null);
    }
  }

  const allowAdmin = role === "owner";
  const active = members?.filter((m) => m.active).length ?? 0;

  return (
    <SettingsPage
      title="Team members"
      description={
        manager
          ? `People who can work in ${ws.name}. Give each person their own login and only the access they need.`
          : `People who can work in ${ws.name}.`
      }
    >
      <SettingsSection
        heading={members ? `${members.length} ${members.length === 1 ? "member" : "members"}${active < members.length ? `, ${members.length - active} deactivated` : ""}` : "Members"}
        action={
          manager ? (
            <Button size="sm" onClick={() => setAdding(true)}>
              <UserPlus className="size-4" /> Add member
            </Button>
          ) : null
        }
      >
        <FormError>{error}</FormError>
        <div className={cardClass}>
          {members === null ? <p className="px-5 py-4 text-sm text-faint">Loading…</p> : null}
          {members?.map((m, i) => (
            <div key={m.id} className={`flex items-center gap-3 px-5 py-3.5 ${i ? "border-t border-line" : ""}`}>
              <span
                className={`grid size-9 shrink-0 place-items-center rounded-full text-[13px] font-semibold ${
                  m.active ? "bg-near text-white" : "bg-stone text-faint"
                }`}
              >
                {m.name.trim().charAt(0).toUpperCase()}
              </span>
              <div className="min-w-0 flex-1">
                <p className={`truncate text-sm font-semibold tracking-[-0.01em] ${m.active ? "" : "text-muted"}`}>
                  {m.name}
                  {m.id === me?.user.id ? <span className="ml-1.5 text-xs font-normal text-faint">(you)</span> : null}
                </p>
                <p className="truncate text-[13px] text-muted">{m.email}</p>
              </div>
              <span className="hidden text-xs text-faint md:block">Joined {formatDate(m.joined_at)}</span>
              {m.active ? null : <span className="rounded-full bg-danger-soft px-2.5 py-0.5 text-[11.5px] font-medium text-danger">Deactivated</span>}
              <AccessBadge member={m} />
              {manager ? (
                <span className="w-8 shrink-0">
                  {m.can_manage ? (
                    <MemberMenu member={m} busy={busyId === m.id} onAction={(action) => setDialog({ action, member: m })} onToggleActive={() => void toggleActive(m)} />
                  ) : null}
                </span>
              ) : null}
            </div>
          ))}
        </div>
      </SettingsSection>

      <SettingsSection heading="What each access level can do">
        <div className={`${cardClass} overflow-x-auto`}>
          <table className="w-full min-w-[520px] text-[13px]">
            <thead>
              <tr className="bg-paper text-left text-[12px] text-muted">
                <th className="px-5 py-2.5 font-medium">Area</th>
                <th className="px-3 py-2.5 font-medium">Admin</th>
                <th className="px-3 py-2.5 font-medium">Editor</th>
                <th className="px-3 py-2.5 font-medium">Viewer</th>
              </tr>
            </thead>
            <tbody>
              {AREAS.map((area) => (
                <tr key={area.id} className="border-t border-line">
                  <td className="px-5 py-2.5 font-medium">{area.label}</td>
                  {(["admin", "member", "viewer"] as const).map((r) => {
                    const level = PRESETS[r][area.id];
                    return (
                      <td key={r} className={`px-3 py-2.5 ${level === "none" ? "text-faint" : "text-ink"}`}>
                        {area.names?.[level] ?? LEVEL_NAME[level]}
                      </td>
                    );
                  })}
                </tr>
              ))}
              <tr className="border-t border-line">
                <td className="px-5 py-2.5 font-medium">Manage the team</td>
                <td className="px-3 py-2.5">Allowed</td>
                <td className="px-3 py-2.5 text-faint">Not allowed</td>
                <td className="px-3 py-2.5 text-faint">Not allowed</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="text-[13px] text-muted">Custom access sets each area separately for one person.</p>
      </SettingsSection>

      {adding ? <AddMemberDialog ws={ws.id} allowAdmin={allowAdmin} onDone={done} onClose={() => setAdding(false)} /> : null}
      {dialog?.action === "edit" ? <EditAccessDialog ws={ws.id} member={dialog.member} allowAdmin={allowAdmin} onDone={done} onClose={() => setDialog(null)} /> : null}
      {dialog?.action === "password" ? <ResetPasswordDialog ws={ws.id} member={dialog.member} onDone={done} onClose={() => setDialog(null)} /> : null}
      {dialog?.action === "remove" ? <RemoveDialog ws={ws.id} wsName={ws.name} member={dialog.member} onDone={done} onClose={() => setDialog(null)} /> : null}
    </SettingsPage>
  );
}
