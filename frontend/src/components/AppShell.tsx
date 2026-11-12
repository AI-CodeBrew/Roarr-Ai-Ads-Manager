import { ArrowLeft, Menu, MessageSquare, PanelLeftClose, Plus, Settings, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, type ConversationSummary, type WorkspaceUsage } from "../lib/api";
import { useWorkspaceId } from "../lib/auth";
import { relativeTime } from "../lib/format";
import { ModelsProvider } from "../lib/models";
import { preSettingsPath, rememberPreSettingsPath, SETTINGS_SECTIONS } from "../lib/settings-nav";
import AccountMenu from "./AccountMenu";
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

const row = (selected: boolean, collapsed = false) =>
  `flex items-center rounded-lg text-[13px] transition-colors ${collapsed ? "justify-center py-1.5" : "gap-2 px-2 py-1.5"} ${
    selected ? "bg-selected font-medium text-ink" : "text-ink hover:bg-hover"
  }`;

function Brand({ label, collapsed }: { label: string; collapsed: boolean }) {
  return (
    <span className="flex min-w-0 items-center gap-2">
      <img src="/favicon.svg" alt="" className="size-5 shrink-0" />
      {collapsed ? null : <span className="truncate text-[14px] leading-none font-medium tracking-[-0.02em]">{label}</span>}
    </span>
  );
}

function IconButton({ label, onClick, children, className = "" }: { label: string; onClick: () => void; children: ReactNode; className?: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className={`grid size-7 shrink-0 place-items-center rounded-lg text-muted hover:bg-hover hover:text-ink ${className}`}
    >
      {children}
    </button>
  );
}

export default function AppShell() {
  const ws = useWorkspaceId();
  const navigate = useNavigate();
  const location = useLocation();
  const path = location.pathname;
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsedPref, setCollapsedPref] = useState(readCollapsed);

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

  async function deleteChat(c: ConversationSummary) {
    if (!window.confirm(`Delete "${c.title}"? This can't be undone.`)) return;
    await api(`/workspaces/${ws}/conversations/${c.id}`, { method: "DELETE" }).catch(() => undefined);
    setConversations((list) => list.filter((x) => x.id !== c.id));
    if (activeChat === c.id) navigate("/chat");
  }

  const sidebar = (mobile: boolean) => {
    // Settings always shows labels; the drawer on phones is always expanded.
    const collapsed = !mobile && !inSettings && collapsedPref;
    return (
      <aside
        className={`flex h-full shrink-0 flex-col border-r border-hairline bg-sidebar transition-[width] duration-200 ${
          collapsed ? "w-16" : "w-[248px]"
        }`}
      >
        <div className={`flex min-h-0 flex-1 flex-col ${collapsed ? "px-1.5" : "px-2"}`}>
          {/* Brand row: collapse, or back out of settings */}
          <div className={`flex h-12 shrink-0 items-center ${collapsed ? "justify-center" : "gap-1 pr-0.5 pl-1.5"}`}>
            {collapsed ? (
              <button type="button" onClick={() => setCollapsedPref(false)} aria-label="Expand sidebar" title="Expand sidebar" className="grid size-8 place-items-center rounded-lg hover:bg-hover">
                <img src="/favicon.svg" alt="" className="size-5" />
              </button>
            ) : (
              <>
                <div className="min-w-0 flex-1">
                  <Brand label={inSettings ? "Settings" : "Roarr AI"} collapsed={false} />
                </div>
                {inSettings ? (
                  <IconButton label="Back" onClick={() => navigate(preSettingsPath())}>
                    <ArrowLeft className="size-4" />
                  </IconButton>
                ) : mobile ? null : (
                  <IconButton label="Collapse sidebar" onClick={() => setCollapsedPref(true)}>
                    <PanelLeftClose className="size-4" />
                  </IconButton>
                )}
              </>
            )}
          </div>

          {inSettings ? (
            <nav aria-label="Settings" className="flex flex-col gap-4 overflow-y-auto py-1">
              {SETTINGS_SECTIONS.map((section) => (
                <div key={section.heading}>
                  <p className="mb-1 px-2 text-[12px] text-faint">{section.heading}</p>
                  <div className="flex flex-col gap-0.5">
                    {section.items.map((item) => (
                      <NavLink key={item.id} to={item.to} className={({ isActive }) => row(isActive)}>
                        {item.label}
                      </NavLink>
                    ))}
                  </div>
                </div>
              ))}
            </nav>
          ) : (
            <>
              <nav aria-label="Main" className="flex shrink-0 flex-col gap-0.5 py-1">
                {collapsed ? (
                  <button type="button" onClick={newChat} title="New chat (⌘K)" aria-label="New chat" className={row(false, true)}>
                    <Plus className="size-4" />
                  </button>
                ) : null}
                {collapsed ? (
                  <Link to="/chat" title="Chat" aria-label="Chat" className={row(path === "/chat" || !!activeChat, true)}>
                    <MessageSquare className="size-4 shrink-0" />
                  </Link>
                ) : (
                  <div className={`${row(path === "/chat" || !!activeChat)} pr-1`}>
                    <Link to="/chat" className="flex min-w-0 flex-1 items-center gap-2">
                      <MessageSquare className="size-4 shrink-0" />
                      <span className="truncate">Chat</span>
                    </Link>
                    <button
                      type="button"
                      onClick={newChat}
                      aria-label="New chat"
                      title="New chat (⌘K)"
                      className="grid size-5 shrink-0 place-items-center rounded-md text-muted hover:bg-canvas hover:text-ink"
                    >
                      <Plus className="size-3.5" />
                    </button>
                  </div>
                )}
              </nav>

              {collapsed ? (
                <div className="flex-1" />
              ) : (
                <div className="mt-4 flex min-h-0 flex-1 flex-col">
                  <p className="mb-1 px-2 text-[12px] text-faint">Recents</p>
                  <div className="min-h-0 flex-1 overflow-y-auto pb-2">
                    {conversations.length === 0 ? <p className="px-2 py-1 text-[13px] text-faint">No chats yet</p> : null}
                    <div className="flex flex-col gap-0.5">
                      {conversations.map((c) => {
                        const active = activeChat === c.id;
                        return (
                          <div
                            key={c.id}
                            className={`group flex min-w-0 items-center gap-1 rounded-lg px-2 py-1 ${
                              active ? "bg-selected text-ink" : "text-muted hover:bg-hover hover:text-ink"
                            }`}
                          >
                            {c.running ? (
                              <span className="spin size-2.5 shrink-0 rounded-full border-[1.5px] border-line border-t-muted" title="Working…" />
                            ) : null}
                            <Link to={`/chat/${c.id}`} title={c.title} className="min-w-0 flex-1 truncate text-[13px] leading-snug">
                              {c.title}
                            </Link>
                            <span className="relative h-5 w-8 shrink-0">
                              <span className="absolute inset-0 flex items-center justify-end text-[11px] text-faint tabular-nums group-hover:opacity-0">
                                {relativeTime(c.updated_at ?? c.created_at)}
                              </span>
                              <button
                                type="button"
                                onClick={() => void deleteChat(c)}
                                aria-label={`Delete chat: ${c.title}`}
                                className="absolute inset-0 grid place-items-center rounded-full text-faint opacity-0 group-hover:opacity-100 hover:bg-danger-soft hover:text-danger focus-visible:opacity-100"
                              >
                                <Trash2 className="size-3.5" />
                              </button>
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                </div>
              )}
            </>
          )}
          {inSettings ? <div className="flex-1" /> : null}
        </div>

        <div className={`shrink-0 pt-1 pb-2 ${collapsed ? "px-1.5" : "px-2"}`}>
          {inSettings ? null : (
            <Link
              to="/settings/general"
              onClick={() => rememberPreSettingsPath(path)}
              title={collapsed ? "Settings" : undefined}
              aria-label="Settings"
              className={`${row(false, collapsed)} mb-0.5`}
            >
              <Settings className="size-4 shrink-0" />
              {collapsed ? null : "Settings"}
            </Link>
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
          <div className="flex-1 bg-black/30" onClick={() => setMobileOpen(false)} />
        </div>
      ) : null}
      <main className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2 border-b border-hairline bg-canvas px-4 py-2.5 md:hidden">
          <button onClick={() => setMobileOpen(true)} aria-label="Open menu" className="rounded p-1 text-muted">
            <Menu className="size-5" />
          </button>
          <Brand label={inSettings ? "Settings" : "Roarr AI"} collapsed={false} />
        </div>
        <ModelsProvider>
          <Outlet context={{ refreshConversations, refreshUsage, workspaceUsage } satisfies ShellContext} />
        </ModelsProvider>
      </main>
    </div>
  );
}
