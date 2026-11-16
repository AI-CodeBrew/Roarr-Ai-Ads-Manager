import { LayoutDashboard, LogOut, Shield, UserPlus, Users } from "lucide-react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { Logo } from "../../components/ui";
import { api } from "../../lib/api";

const NAV = [
  { to: "/admin/dashboard", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/admin/pending", label: "Pending", icon: Shield, end: true },
  { to: "/admin/users", label: "Users", icon: Users, end: true },
  { to: "/admin/users/new", label: "Add user", icon: UserPlus, end: true },
];

export default function AdminShell({ email }: { email: string | null }) {
  const navigate = useNavigate();

  async function logout() {
    await api("/admin/logout", { method: "POST" }).catch(() => undefined);
    navigate("/admin", { replace: true });
    window.location.reload();
  }

  return (
    <div className="flex min-h-full bg-canvas">
      <aside className="flex w-[220px] shrink-0 flex-col border-r border-line bg-paper">
        <div className="flex items-center gap-2 border-b border-line px-4 py-4">
          <Logo />
          <span className="text-[12px] font-semibold tracking-wide text-muted uppercase">Admin</span>
        </div>
        <nav className="flex flex-1 flex-col gap-0.5 p-2" aria-label="Admin">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-[10px] px-3 py-2 text-[13px] font-medium transition-colors ${
                  isActive ? "bg-near text-white" : "text-ink hover:bg-hover"
                }`
              }
            >
              <item.icon className="size-4 shrink-0" />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-line p-3">
          {email ? <p className="mb-2 truncate px-1 text-[11px] text-faint">{email}</p> : null}
          <button
            type="button"
            onClick={() => void logout()}
            className="flex w-full items-center gap-2 rounded-[10px] px-3 py-2 text-[13px] font-medium text-danger hover:bg-danger-soft"
          >
            <LogOut className="size-4" /> Log out
          </button>
        </div>
      </aside>
      <main className="min-w-0 flex-1 overflow-auto">
        <Outlet />
      </main>
    </div>
  );
}
