import { useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Logo } from "../../components/ui";
import { api } from "../../lib/api";
import { AdminCacheProvider } from "./cache";
import AdminDashboard from "./Dashboard";
import AdminLogin from "./AdminLogin";
import AdminEditUser from "./EditUser";
import AdminNewUser from "./NewUser";
import AdminPending from "./Pending";
import AdminShell from "./AdminShell";
import AdminUsers from "./Users";

export default function AdminApp() {
  const [checking, setChecking] = useState(true);
  const [authed, setAuthed] = useState(false);
  const [email, setEmail] = useState<string | null>(null);

  useEffect(() => {
    api<{ authenticated: boolean; email: string | null }>("/admin/session")
      .then((s) => {
        setAuthed(s.authenticated);
        setEmail(s.email);
      })
      .catch(() => setAuthed(false))
      .finally(() => setChecking(false));
  }, []);

  if (checking) {
    return (
      <div className="grid h-full place-items-center" role="status" aria-label="Loading">
        <Logo className="animate-pulse" />
      </div>
    );
  }

  if (!authed) {
    return (
      <AdminLogin
        onSuccess={(e) => {
          setEmail(e);
          setAuthed(true);
        }}
      />
    );
  }

  return (
    <AdminCacheProvider>
      <Routes>
        <Route element={<AdminShell email={email} />}>
          <Route index element={<Navigate to="dashboard" replace />} />
          <Route path="dashboard" element={<AdminDashboard />} />
          <Route path="pending" element={<AdminPending />} />
          <Route path="users" element={<AdminUsers />} />
          <Route path="users/new" element={<AdminNewUser />} />
          <Route path="users/:userId" element={<AdminEditUser />} />
          <Route path="*" element={<Navigate to="dashboard" replace />} />
        </Route>
      </Routes>
    </AdminCacheProvider>
  );
}
