import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type AccessArea, type AccessLevel, type Me } from "./api";

interface AuthState {
  me: Me | null;
  loading: boolean;
  setMe: (me: Me | null) => void;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
}

export type WorkspaceInfo = Me["workspaces"][number];
const WORKSPACE_KEY = "roarr.workspace";

function storedWorkspace(): string | null {
  try {
    return localStorage.getItem(WORKSPACE_KEY);
  } catch {
    return null;
  }
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api<Me>("/me")
      .then(setMe)
      .catch((e) => {
        if (!(e instanceof ApiError && e.status === 401)) console.error(e);
      })
      .finally(() => setLoading(false));
  }, []);

  const logout = useCallback(async () => {
    await api("/auth/logout", { method: "POST" });
    setMe(null);
  }, []);

  const refresh = useCallback(async () => {
    setMe(await api<Me>("/me"));
  }, []);

  return <AuthContext.Provider value={{ me, loading, setMe, refresh, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}

/** The workspace you're working in: the one you last switched to, else your first. */
export function useActiveWorkspace(): WorkspaceInfo {
  const { me } = useAuth();
  const stored = storedWorkspace();
  const ws = me?.workspaces.find((w) => w.id === stored) ?? me?.workspaces[0];
  if (!ws) throw new Error("No workspace");
  return ws;
}

const RANK: Record<AccessLevel, number> = { none: 0, read: 1, write: 2 };

/** What you may do in the active workspace. The server enforces it; this only shapes the UI. */
export function useAccess() {
  const ws = useActiveWorkspace();
  const manager = ws.role === "owner" || ws.role === "admin";
  return {
    role: ws.role,
    /** Owners and admins: full access, and they manage the team. */
    manager,
    can: (area: AccessArea, level: AccessLevel = "read") =>
      manager || !ws.permissions || RANK[ws.permissions[area] ?? "none"] >= RANK[level],
  };
}

export function useWorkspaceId(): string {
  return useActiveWorkspace().id;
}

/** Switch workspace: everything on screen belongs to one workspace, so start fresh in its chat. */
export function switchWorkspace(id: string) {
  try {
    localStorage.setItem(WORKSPACE_KEY, id);
  } catch {
    /* falls back to the first workspace */
  }
  window.location.assign("/chat");
}
