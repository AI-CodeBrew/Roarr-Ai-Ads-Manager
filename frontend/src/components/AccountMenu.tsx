import { Check, ChevronRight, ChevronsUpDown, LogOut, Plus, Shield } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../lib/api";
import { switchWorkspace, useActiveWorkspace, useAuth } from "../lib/auth";

const initial = (s: string) => s.trim().charAt(0).toUpperCase() || "?";
const MANAGERS = ["owner", "admin"];

function Avatar({ name, size = "size-7" }: { name: string; size?: string }) {
  return (
    <span className={`grid ${size} shrink-0 place-items-center rounded-full bg-gradient-to-br from-[#4a73f0] to-[#0891b2] text-[12px] font-semibold text-white`}>
      {initial(name)}
    </span>
  );
}

function Divider() {
  return <div className="mx-2.5 my-1 border-t border-hairline" />;
}

/** Name a new workspace in the active organization; switches to it once created. */
export function NewWorkspaceDialog({ organizationId, onClose }: { organizationId: string; onClose: () => void }) {
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError("");
    try {
      const ws = await api<{ id: string }>(`/organizations/${organizationId}/workspaces`, {
        method: "POST",
        json: { name },
      });
      switchWorkspace(ws.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't create the workspace");
      setBusy(false);
    }
  }
  return createPortal(
    <div className="fixed inset-0 z-[80] grid place-items-center bg-near/40 p-4 backdrop-blur-[2px]" onMouseDown={onClose}>
      <form
        onSubmit={submit}
        onMouseDown={(e) => e.stopPropagation()}
        className="w-full max-w-sm rounded-2xl border border-hairline bg-canvas p-5 shadow-pop"
      >
        <h2 className="font-display text-[17px] font-semibold tracking-[-0.01em]">New workspace</h2>
        <p className="mt-1 text-sm text-muted">
          A separate space for another store or brand: its own chats, connectors, memory and assets.
        </p>
        <input
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="e.g. UK store"
          maxLength={200}
          aria-label="Workspace name"
          className="mt-4 h-10 w-full rounded-[10px] border border-line bg-canvas px-3 text-sm outline-none focus:border-focus focus:ring-4 focus:ring-focus/15"
        />
        {error ? <p className="mt-2 text-sm text-danger">{error}</p> : null}
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" onClick={onClose} className="h-9 rounded-[10px] px-3.5 text-[13px] font-medium text-muted hover:bg-hover hover:text-ink">
            Cancel
          </button>
          <button
            type="submit"
            disabled={busy || !name.trim()}
            className="h-9 rounded-[10px] bg-near px-4 text-[13px] font-medium text-white hover:bg-near-hover disabled:opacity-45"
          >
            {busy ? "Creating…" : "Create"}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}

/** Bottom of the sidebar: who you are and which organization / workspace you're in. The menu
 *  switches workspace, creates one, and logs out. */
export default function AccountMenu({ collapsed }: { collapsed: boolean }) {
  const { me, logout } = useAuth();
  const active = useActiveWorkspace();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [flyout, setFlyout] = useState(false);
  const [creating, setCreating] = useState(false);
  const [style, setStyle] = useState<CSSProperties>({});
  const trigger = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const closeTimer = useRef<number | null>(null);

  const org = me?.organizations.find((o) => o.id === active.organization_id);
  const orgName = org?.name ?? "Organization";

  useLayoutEffect(() => {
    if (!open) return;
    const place = () => {
      const r = trigger.current?.getBoundingClientRect();
      if (!r) return;
      setStyle(
        collapsed
          ? { position: "fixed", left: r.right + 8, bottom: window.innerHeight - r.bottom, width: 248 }
          : { position: "fixed", left: r.left, bottom: window.innerHeight - r.top + 8, width: Math.max(r.width, 232) },
      );
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [open, collapsed]);

  useEffect(() => {
    if (!open) {
      setFlyout(false);
      return;
    }
    const outside = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!trigger.current?.contains(t) && !popup.current?.contains(t)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  if (!me) return null;
  const groups = me.organizations
    .map((o) => ({ ...o, workspaces: me.workspaces.filter((w) => w.organization_id === o.id) }))
    .filter((g) => g.workspaces.length);
  const canCreate = MANAGERS.includes(org?.role ?? "");

  const openFlyout = () => {
    if (closeTimer.current) window.clearTimeout(closeTimer.current);
    setFlyout(true);
  };
  const closeFlyout = () => {
    if (closeTimer.current) window.clearTimeout(closeTimer.current);
    closeTimer.current = window.setTimeout(() => setFlyout(false), 200);
  };

  const workspaces = (
    <div className="max-h-[22rem] overflow-y-auto p-1">
      {groups.map((g) => (
        <div key={g.id} className="pb-1">
          <div className="flex items-center gap-2.5 px-2.5 py-1.5">
            <span className="grid size-7 shrink-0 place-items-center rounded-full bg-selected text-[12px] font-semibold">
              {initial(g.name)}
            </span>
            <span className="min-w-0">
              <span className="block truncate text-[13px] font-medium">{g.name}</span>
              <span className="block text-[11px] text-faint">Organization</span>
            </span>
          </div>
          {g.workspaces.map((w) => (
            <button
              key={w.id}
              type="button"
              onClick={() => (w.id === active.id ? setOpen(false) : switchWorkspace(w.id))}
              className={`flex w-full items-center gap-2 rounded-lg py-1.5 pr-2.5 pl-12 text-left text-[13px] ${
                w.id === active.id ? "bg-selected text-ink" : "text-muted hover:bg-hover hover:text-ink"
              }`}
            >
              <span className="min-w-0 flex-1 truncate">{w.name}</span>
              {w.id === active.id ? <Check className="size-3.5 shrink-0 text-muted" /> : null}
            </button>
          ))}
        </div>
      ))}
    </div>
  );
  const newWorkspace = canCreate ? (
    <div className="border-t border-hairline p-1">
      <button
        type="button"
        onClick={() => {
          setOpen(false);
          setCreating(true);
        }}
        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] text-muted hover:bg-hover hover:text-ink"
      >
        <Plus className="size-3.5" /> New workspace
      </button>
    </div>
  ) : null;
  const mobile = typeof window !== "undefined" && !window.matchMedia("(min-width: 768px)").matches;

  const menu = open ? (
    <div ref={popup} style={style} className="z-[60] rounded-xl border border-line bg-canvas shadow-pop">
      <div className="px-3 pt-3 pb-2">
        <p className="truncate text-[13px] font-medium">{me.user.name}</p>
        <p className="truncate text-[12px] text-faint">{me.user.email}</p>
      </div>
      <Divider />
      <div className="relative p-1" {...(mobile ? {} : { onMouseEnter: openFlyout, onMouseLeave: closeFlyout })}>
        <button
          type="button"
          onClick={() => setFlyout((f) => !f)}
          aria-expanded={flyout}
          aria-haspopup="menu"
          className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left ${flyout ? "bg-hover" : "hover:bg-hover"}`}
        >
          <span className="grid size-7 shrink-0 place-items-center rounded-full bg-selected text-[12px] font-semibold">
            {initial(orgName)}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-medium">{orgName}</span>
            <span className="block truncate text-[11px] text-faint">{active.name}</span>
          </span>
          <ChevronRight className={`size-4 shrink-0 text-faint transition-transform ${flyout && mobile ? "rotate-90" : ""}`} />
        </button>
        {flyout && mobile ? (
          <div className="mt-1 rounded-lg border border-line bg-paper">
            {workspaces}
            {newWorkspace}
          </div>
        ) : null}
        {flyout && !mobile ? (
          <div
            className="absolute bottom-0 left-full z-[70] ml-2 w-64 overflow-hidden rounded-xl border border-line bg-canvas shadow-pop"
            onMouseEnter={openFlyout}
            onMouseLeave={closeFlyout}
          >
            <span aria-hidden className="absolute bottom-0 -left-3 h-full w-3" />
            {workspaces}
            {newWorkspace}
          </div>
        ) : null}
      </div>
      <Divider />
      <div className="p-1 pb-1.5">
        {me.user.is_platform_admin ? (
          <button
            type="button"
            onClick={() => {
              setOpen(false);
              navigate("/admin");
            }}
            className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[13px] text-ink hover:bg-hover"
          >
            <Shield className="size-4" /> Admin
          </button>
        ) : null}
        <button
          type="button"
          onClick={() => logout().then(() => navigate("/login"))}
          className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[13px] text-danger hover:bg-danger-soft"
        >
          <LogOut className="size-4" /> Log out
        </button>
      </div>
    </div>
  ) : null;

  return (
    <>
      <button
        ref={trigger}
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-label="Account menu"
        title={collapsed ? `${orgName} · ${active.name}` : undefined}
        className={`flex items-center rounded-[10px] text-left text-white transition-colors hover:bg-white/[0.08] ${
          collapsed ? "size-9 justify-center" : "w-full gap-2.5 px-2 py-1.5"
        } ${open ? "bg-white/[0.08]" : ""}`}
      >
        <Avatar name={me.user.name} />
        {collapsed ? null : (
          <>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[13px] leading-tight font-medium">{me.user.name}</span>
              <span className="block truncate text-[11.5px] leading-tight text-white/55">
                {orgName} · {active.name}
              </span>
            </span>
            <ChevronsUpDown className="size-3.5 shrink-0 text-white/45" />
          </>
        )}
      </button>
      {menu ? createPortal(menu, document.body) : null}
      {creating && org ? <NewWorkspaceDialog organizationId={org.id} onClose={() => setCreating(false)} /> : null}
    </>
  );
}
