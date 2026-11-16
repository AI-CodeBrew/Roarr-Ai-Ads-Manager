/**
 * In-memory admin cache: fetch each tab once, reuse until a mutation patches it.
 * Mutations update the affected row / list locally — no full refetch.
 */
import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError } from "../../lib/api";
import type { AdminUser, AdminUserCard, DashboardData } from "./types";

type UsersKey = string;

interface AdminCacheApi {
  getDashboard: () => Promise<DashboardData>;
  getPending: () => Promise<AdminUserCard[]>;
  getUsers: (status: UsersKey) => Promise<AdminUser[]>;
  /** Instant read if already loaded (no network). */
  peekDashboard: () => DashboardData | null;
  peekPending: () => AdminUserCard[] | null;
  peekUsers: (status: UsersKey) => AdminUser[] | null;
  approve: (id: string) => Promise<void>;
  reject: (id: string) => Promise<void>;
  setActive: (id: string, active: boolean) => Promise<AdminUserCard>;
  resetPassword: (id: string, password?: string) => Promise<string>;
  afterCreate: (user: AdminUserCard) => void;
  patchUser: (user: Partial<AdminUser> & { id: string }) => void;
  bump: number; // subscribe to re-render when cache mutates
}

const Ctx = createContext<AdminCacheApi | null>(null);

function usersUrl(status: UsersKey) {
  return status === "all" ? "/admin/users" : `/admin/users?status=${encodeURIComponent(status)}`;
}

export function AdminCacheProvider({ children }: { children: ReactNode }) {
  const dash = useRef<DashboardData | null>(null);
  const pending = useRef<AdminUserCard[] | null>(null);
  const users = useRef<Record<UsersKey, AdminUser[] | undefined>>({});
  const inflight = useRef<Map<string, Promise<unknown>>>(new Map());
  const [bump, setBump] = useState(0);
  const touch = () => setBump((n) => n + 1);

  const once = useCallback(async <T,>(key: string, run: () => Promise<T>): Promise<T> => {
    const existing = inflight.current.get(key);
    if (existing) return existing as Promise<T>;
    const p = run().finally(() => inflight.current.delete(key));
    inflight.current.set(key, p);
    return p;
  }, []);

  const patchDashboardCounts = useCallback((fn: (c: DashboardData["counts"]) => void) => {
    if (!dash.current) return;
    fn(dash.current.counts);
    touch();
  }, []);

  const patchUserEverywhere = useCallback((id: string, patch: Partial<AdminUser>) => {
    for (const key of Object.keys(users.current)) {
      const list = users.current[key];
      if (!list) continue;
      const i = list.findIndex((u) => u.id === id);
      if (i >= 0) {
        list[i] = { ...list[i], ...patch };
        // Drop from filter lists that no longer match
        const u = list[i];
        if (key === "active" && (!u.is_active || u.approval_status !== "approved")) {
          users.current[key] = list.filter((x) => x.id !== id);
        } else if (key === "suspended" && (u.is_active || u.approval_status !== "approved")) {
          users.current[key] = list.filter((x) => x.id !== id);
        } else if (key === "pending" && u.approval_status !== "pending") {
          users.current[key] = list.filter((x) => x.id !== id);
        } else if (key === "rejected" && u.approval_status !== "rejected") {
          users.current[key] = list.filter((x) => x.id !== id);
        }
      }
    }
    if (pending.current) {
      pending.current = pending.current.filter((u) => u.id !== id || (patch.approval_status ?? u.approval_status) === "pending");
      if (patch.approval_status && patch.approval_status !== "pending") {
        pending.current = pending.current.filter((u) => u.id !== id);
      }
    }
    if (dash.current?.recent_pending && patch.approval_status && patch.approval_status !== "pending") {
      dash.current.recent_pending = dash.current.recent_pending.filter((u) => u.id !== id);
    }
    touch();
  }, []);

  const api_ = useMemo<AdminCacheApi>(
    () => ({
      bump,
      peekDashboard: () => dash.current,
      peekPending: () => pending.current,
      peekUsers: (status) => users.current[status] ?? null,

      getDashboard: () =>
        once("dashboard", async () => {
          if (dash.current) return dash.current;
          const d = await api<DashboardData>("/admin/dashboard");
          dash.current = d;
          touch();
          return d;
        }),

      getPending: () =>
        once("pending", async () => {
          if (pending.current) return pending.current;
          const res = await api<{ pending: AdminUserCard[] }>("/admin/pending");
          pending.current = res.pending;
          touch();
          return res.pending;
        }),

      getUsers: (status) =>
        once(`users:${status}`, async () => {
          if (users.current[status]) return users.current[status]!;
          const res = await api<{ users: AdminUser[] }>(usersUrl(status));
          users.current[status] = res.users;
          touch();
          return res.users;
        }),

      approve: async (id) => {
        const card = await api<AdminUserCard>(`/admin/users/${id}/approval`, {
          method: "POST",
          json: { status: "approved" },
        });
        if (pending.current) pending.current = pending.current.filter((u) => u.id !== id);
        patchUserEverywhere(id, { ...card, approval_status: "approved", is_active: true });
        patchDashboardCounts((c) => {
          c.pending = Math.max(0, c.pending - 1);
          c.active += 1;
        });
      },

      reject: async (id) => {
        const card = await api<AdminUserCard>(`/admin/users/${id}/approval`, {
          method: "POST",
          json: { status: "rejected" },
        });
        if (pending.current) pending.current = pending.current.filter((u) => u.id !== id);
        patchUserEverywhere(id, { ...card, approval_status: "rejected" });
        patchDashboardCounts((c) => {
          c.pending = Math.max(0, c.pending - 1);
          c.rejected += 1;
        });
      },

      setActive: async (id, active) => {
        const card = await api<AdminUserCard>(`/admin/users/${id}/active`, {
          method: "PATCH",
          json: { active },
        });
        patchUserEverywhere(id, { ...card, is_active: active });
        patchDashboardCounts((c) => {
          if (active) {
            c.active += 1;
            c.suspended = Math.max(0, c.suspended - 1);
          } else {
            c.suspended += 1;
            c.active = Math.max(0, c.active - 1);
          }
        });
        return card;
      },

      resetPassword: async (id, password) => {
        const res = await api<{ password: string }>(`/admin/users/${id}/reset-password`, {
          method: "POST",
          json: password ? { password } : {},
        });
        // Sessions cleared server-side; just zero the session counters on the row if present
        patchUserEverywhere(id, { active_sessions: 0 } as Partial<AdminUser>);
        return res.password;
      },

      afterCreate: (_user) => {
        // Clear users caches so the next Users visit fetches fresh; bump dashboard locally
        users.current = {};
        patchDashboardCounts((c) => {
          c.total += 1;
          c.active += 1;
        });
        touch();
        void _user;
      },

      patchUser: (user) => {
        patchUserEverywhere(user.id, user);
        // Clear lists so filters refetch with spend/credits
        users.current = {};
        touch();
      },
    }),
    [bump, once, patchDashboardCounts, patchUserEverywhere],
  );

  return <Ctx.Provider value={api_}>{children}</Ctx.Provider>;
}

export function useAdminCache(): AdminCacheApi {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useAdminCache outside provider");
  return ctx;
}

export function toError(err: unknown): string {
  return err instanceof ApiError ? err.message : "Something went wrong";
}
