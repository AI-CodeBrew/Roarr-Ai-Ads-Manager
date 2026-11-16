export interface AdminUserCard {
  id: string;
  name: string;
  email: string;
  approval_status: string;
  is_active: boolean;
  created_at: string | null;
  managed_by?: string | null;
}

export interface AdminUser extends AdminUserCard {
  organizations: { name: string; role: string }[];
  chats_total: number;
  runs_30d: number;
  cost_usd_30d: number;
  connectors: string[];
  active_sessions: number;
  last_session_at: string | null;
}

export interface DashboardData {
  counts: {
    pending: number;
    active: number;
    suspended: number;
    rejected: number;
    total: number;
    runs_30d: number;
    cost_usd_30d: number;
  };
  recent_pending: AdminUserCard[];
}
