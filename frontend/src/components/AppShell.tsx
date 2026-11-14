import { ArrowLeft, Menu, PanelLeftClose, PanelLeftOpen, Plug, Plus, Search, Settings, SquarePen, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, type ConversationSummary, type WorkspaceUsage } from "../lib/api";
import { useAccess, useWorkspaceId } from "../lib/auth";
import { relativeTime } from "../lib/format";
import { ModelsProvider } from "../lib/models";
import { preSettingsPath, rememberPreSettingsPath, SETTINGS_SECTIONS } from "../lib/settings-nav";
import AccountMenu from "./AccountMenu";
import { Logo, Mark } from "./ui";

export interface ShellContext {
  refreshConversations: () => void;
  refreshUsage: () => void;
  workspaceUsage: WorkspaceUsage | null;
}

const COLLAPSED_KEY = "roarr.sidebarCollapsed";

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}

/** A row in the navy sidebar. */
const navRow = (selected: boolean, collapsed = false) =>
  `flex h-9 items-center rounded-[9px] text-[13px] transition-colors ${collapsed ? "justify-center" : "gap-2.5 px-2.5"} ${
    selected ? "bg-white/[0.14] font-medium text-white" : "text-white/70 hover:bg-white/[0.08] hover:text-white"
  }`;

function SideIconButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className="grid size-8 shrink-0 place-items-center rounded-lg text-white/60 transition-colors hover:bg-white/10 hover:text-white"
    >
      {children}
    </button>
  );
}

const GROUPS = ["Today", "Yesterday", "Previous 7 days", "Older"] as const;

/** Conversations bucketed by when they were last active, newest bucket first. */
function groupByDate(list: ConversationSummary[]): { label: string; items: ConversationSummary[] }[] {
  const startOfToday = new Date();
  startOfToday.setHours(0, 0, 0, 0);
  const today = startOfToday.getTime();
  const day = 86_400_000;
  const buckets: ConversationSummary[][] = [[], [], [], []];
  for (const c of list) {
    const t = new Date(c.updated_at ?? c.created_at).getTime();
    const i = Number.isNaN(t) || t >= today ? 0 : t >= today - day ? 1 : t >= today - 7 * day ? 2 : 3;
    buckets[i].push(c);
  }
  return GROUPS.map((label, i) => ({ label, items: buckets[i] })).filter((g) => g.items.length);
}

export default function AppShell() {
  const ws = useWorkspaceId();
  const access = useAccess();
  // Settings pages you have no access to are left out of the menu (the server refuses them anyway).
  const hidden = new Set([
    ...(access.can("integrations") ? [] : ["connectors"]),
    ...(access.can("knowledge") ? [] : ["memory"]),
    ...(access.can("usage") ? [] : ["usage"]),
  ]);
  const navigate = useNavigate();
  const location = useLocation();
  const path = location.pathname;
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsedPref, setCollapsedPref] = useState(readCollapsed);
  const [query, setQuery] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);

  const refreshConversations = useCallback(() => {
    api<ConversationSummary[]>(`/workspaces/${ws}/conversations`).then(setConversations).catch(console.error);
  }, [ws]);
  useEffect(refreshConversations, [refreshConversations]);

  const [workspaceUsage, setWorkspaceUsage] = useState<WorkspaceUsage | null>(null);
  const refreshUsage = useCallback(() => {
    api<WorkspaceUsage>(`/workspaces/${ws}/usage`).then(setWorkspaceUsage).catch(console.error);
  }, [ws]);
  useEffect(refreshUsage, [refreshUsage]);
  useEffect(() => setMobileOpen(false), [path]);

  useEffect(() => {
    try {
      localStorage.setItem(COLLAPSED_KEY, collapsedPref ? "1" : "0");
    } catch {
      /* this session only */
    }
  }, [collapsedPref]);

  const newChat = useCallback(() => navigate("/chat"), [navigate]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== "k") return;
      e.preventDefault();
      newChat();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [newChat]);

  const inSettings = path.startsWith("/settings");
  const activeChat = path.startsWith("/chat/") ? path.split("/")[2] : null;

  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    return groupByDate(q ? conversations.filter((c) => c.title.toLowerCase().includes(q)) : conversations);
  }, [conversations, query]);

  async function deleteChat(c: ConversationSummary) {
    if (!window.confirm(`Delete "${c.title}"? This can't be undone.`)) return;
    await api(`/workspaces/${ws}/conversations/${c.id}`, { method: "DELETE" }).catch(() => undefined);
    setConversations((list) => list.filter((x) => x.id !== c.id));
    if (activeChat === c.id) navigate("/chat");
  }

  function openSearch() {
    setCollapsedPref(false);
    window.setTimeout(() => searchRef.current?.focus(), 220);
  }

  const sidebar = (mobile: boolean) => {
    // Settings always shows labels; the drawer on phones is always expanded.
    const collapsed = !mobile && !inSettings && collapsedPref;
    return (
      <aside
        className={`brand-surface on-navy flex h-full shrink-0 flex-col text-white transition-[width] duration-200 ${
          collapsed ? "w-[68px]" : "w-[272px]"
        }`}
      >
        {/* Brand row */}
        <div className={`flex h-14 shrink-0 items-center ${collapsed ? "justify-center" : "justify-between pr-2.5 pl-4"}`}>
          {collapsed ? (
            <button
              type="button"
              onClick={() => setCollapsedPref(false)}
              aria-label="Expand sidebar"
              title="Expand sidebar"
              className="group relative grid size-9 place-items-center rounded-lg hover:bg-white/10"
            >
              <Mark className="size-7 group-hover:opacity-0" onNavy />
              <PanelLeftOpen className="absolute size-[18px] opacity-0 group-hover:opacity-100" />
            </button>
          ) : (
            <>
              <Link to="/chat" aria-label="Roarr AI home">
                <Logo onNavy />
              </Link>
              {mobile ? (
                <SideIconButton label="Close menu" onClick={() => setMobileOpen(false)}>
                  <X className="size-[18px]" />
                </SideIconButton>
              ) : inSettings ? null : (
                <SideIconButton label="Collapse sidebar" onClick={() => setCollapsedPref(true)}>
                  <PanelLeftClose className="size-[18px]" />
                </SideIconButton>
              )}
            </>
          )}
        </div>

        {inSettings ? (
          <div className="flex min-h-0 flex-1 flex-col px-3">
            <button
              type="button"
              onClick={() => navigate(preSettingsPath())}
              className="mt-1 mb-4 flex h-9 w-full items-center gap-2 rounded-[9px] border border-white/15 bg-white/[0.06] px-2.5 text-[13px] font-medium text-white transition-colors hover:bg-white/[0.12]"
            >
              <ArrowLeft className="size-4" /> Back to chat
            </button>
            <nav aria-label="Settings" className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto pb-3">
              {SETTINGS_SECTIONS.map((section) => (
                <div key={section.heading}>
                  <p className="mb-1.5 px-2.5 text-[11px] font-medium tracking-[0.08em] text-white/45 uppercase">{section.heading}</p>
                  <div className="flex flex-col gap-0.5">
                    {section.items.filter((item) => !hidden.has(item.id)).map((item) => (
                      <NavLink key={item.id} to={item.to} className={({ isActive }) => navRow(isActive)}>
                        <item.icon className="size-4 shrink-0" />
                        {item.label}
                      </NavLink>
                    ))}
                  </div>
                </div>
              ))}
            </nav>
          </div>
        ) : collapsed ? (
          <div className="flex min-h-0 flex-1 flex-col items-center gap-1 px-3 pt-1">
            <button
              type="button"
              onClick={newChat}
              title="New chat (⌘K)"
              aria-label="New chat"
              className="grid size-9 place-items-center rounded-[9px] bg-white text-near transition-colors hover:bg-white/90"
            >
              <SquarePen className="size-4" />
            </button>
            <button type="button" onClick={openSearch} title="Search chats" aria-label="Search chats" className={`${navRow(false, true)} w-9`}>
              <Search className="size-4" />
            </button>
          </div>
        ) : (
          <div className="flex min-h-0 flex-1 flex-col">
            <div className="shrink-0 space-y-2 px-3 pt-1 pb-3">
              <button
                type="button"
                onClick={newChat}
                className="flex h-10 w-full items-center gap-2 rounded-[10px] bg-white px-3 text-[13.5px] font-semibold text-near shadow-card transition-colors hover:bg-white/90"
              >
                <SquarePen className="size-4" />
                New chat
                <kbd className="ml-auto rounded-md bg-near/[0.07] px-1.5 py-0.5 font-sans text-[11px] font-medium text-near/60">⌘K</kbd>
              </button>
              <label className="flex h-9 items-center gap-2 rounded-[9px] border border-white/10 bg-white/[0.06] px-2.5 text-white/55 focus-within:border-white/30 focus-within:bg-white/10">
                <Search className="size-3.5 shrink-0" />
                <input
                  ref={searchRef}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => e.key === "Escape" && setQuery("")}
                  placeholder="Search chats"
                  aria-label="Search chats"
                  className="min-w-0 flex-1 bg-transparent text-[13px] text-white outline-none placeholder:text-white/45 focus-visible:outline-none"
                />
                {query ? (
                  <button type="button" onClick={() => setQuery("")} aria-label="Clear search" className="text-white/50 hover:text-white">
                    <X className="size-3.5" />
                  </button>
                ) : null}
              </label>
            </div>

            <nav aria-label="Chats" className="min-h-0 flex-1 overflow-y-auto px-3 pb-3">
              {conversations.length === 0 ? (
                <p className="px-2.5 py-2 text-[13px] leading-relaxed text-white/50">No chats yet. Start one above.</p>
              ) : groups.length === 0 ? (
                <p className="px-2.5 py-2 text-[13px] text-white/50">No chats match “{query.trim()}”.</p>
              ) : null}
              {groups.map((g) => (
                <div key={g.label} className="mb-4 last:mb-0">
                  <p className="mb-1 px-2.5 text-[11px] font-medium tracking-[0.08em] text-white/45 uppercase">{g.label}</p>
                  <div className="flex flex-col gap-0.5">
                    {g.items.map((c) => {
                      const active = activeChat === c.id;
                      return (
                        <div
                          key={c.id}
                          className={`group flex h-9 min-w-0 items-center gap-2 rounded-[9px] pr-1.5 pl-2.5 transition-colors ${
                            active ? "bg-white/[0.14] text-white" : "text-white/70 hover:bg-white/[0.08] hover:text-white"
                          }`}
                        >
                          {c.running ? (
                            <span className="spin size-3 shrink-0 rounded-full border-[1.5px] border-white/25 border-t-accent" title="Working…" />
                          ) : null}
                          <Link
                            to={`/chat/${c.id}`}
                            title={c.title}
                            className={`min-w-0 flex-1 truncate text-[13px] leading-9 ${active ? "font-medium" : ""}`}
                          >
                            {c.title}
                          </Link>
                          <span className="relative h-6 w-7 shrink-0">
                            <span className="absolute inset-0 flex items-center justify-end text-[11px] text-white/40 tabular-nums group-focus-within:opacity-0 group-hover:opacity-0">
                              {relativeTime(c.updated_at ?? c.created_at)}
                            </span>
                            <button
                              type="button"
                              onClick={() => void deleteChat(c)}
                              aria-label={`Delete chat: ${c.title}`}
                              title="Delete chat"
                              className="absolute inset-0 grid place-items-center rounded-md text-white/60 opacity-0 group-hover:opacity-100 hover:bg-white/15 hover:text-white focus-visible:opacity-100"
                            >
                              <Trash2 className="size-3.5" />
                            </button>
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </nav>
          </div>
        )}

        {/* Workspace shortcuts and the account */}
        <div className={`shrink-0 border-t border-white/10 px-3 pt-2 pb-3 ${collapsed ? "flex flex-col items-center" : ""}`}>
          {inSettings ? null : (
            <div className={`mb-1 flex flex-col gap-0.5 ${collapsed ? "items-center" : ""}`}>
              {hidden.has("connectors") ? null : (
                <Link
                  to="/settings/connectors"
                  onClick={() => rememberPreSettingsPath(path)}
                  title={collapsed ? "Integrations" : undefined}
                  aria-label="Integrations"
                  className={`${navRow(false, collapsed)} ${collapsed ? "w-9" : ""}`}
                >
                  <Plug className="size-4 shrink-0" />
                  {collapsed ? null : "Integrations"}
                </Link>
              )}
              <Link
                to="/settings/general"
                onClick={() => rememberPreSettingsPath(path)}
                title={collapsed ? "Settings" : undefined}
                aria-label="Settings"
                className={`${navRow(false, collapsed)} ${collapsed ? "w-9" : ""}`}
              >
                <Settings className="size-4 shrink-0" />
                {collapsed ? null : "Settings"}
              </Link>
            </div>
          )}
          <AccountMenu collapsed={collapsed} />
        </div>
      </aside>
    );
  };

  return (
    <div className="flex h-full">
      <div className="hidden md:block">{sidebar(false)}</div>
      {mobileOpen ? (
        <div className="fixed inset-0 z-40 flex md:hidden">
          {sidebar(true)}
          <div className="flex-1 bg-near/50" onClick={() => setMobileOpen(false)} />
        </div>
      ) : null}
      <main className="flex min-w-0 flex-1 flex-col bg-canvas">
        <div className="flex h-14 shrink-0 items-center gap-2 border-b border-line bg-canvas px-3 md:hidden">
          <button
            onClick={() => setMobileOpen(true)}
            aria-label="Open menu"
            className="grid size-9 place-items-center rounded-lg text-muted hover:bg-hover hover:text-ink"
          >
            <Menu className="size-5" />
          </button>
          <Logo />
          <button
            onClick={newChat}
            aria-label="New chat"
            className="ml-auto grid size-9 place-items-center rounded-lg text-muted hover:bg-hover hover:text-ink"
          >
            <Plus className="size-5" />
          </button>
        </div>
        <ModelsProvider>
          <Outlet context={{ refreshConversations, refreshUsage, workspaceUsage } satisfies ShellContext} />
        </ModelsProvider>
      </main>
    </div>
  );
}
