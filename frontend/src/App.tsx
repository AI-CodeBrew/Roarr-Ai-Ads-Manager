import type { ReactNode } from "react";
import { Navigate, Route, Routes, useParams } from "react-router-dom";
import AppShell from "./components/AppShell";
import { Mark } from "./components/ui";
import { useAuth } from "./lib/auth";
import ChatPage from "./pages/Chat";
import ConnectorsPage from "./pages/Connectors";
import GeneralSettings from "./pages/settings/General";
import MembersSettings from "./pages/settings/Members";
import MemorySettings from "./pages/settings/Memory";
import OrganizationSettings from "./pages/settings/Organization";
import PlansSettings from "./pages/settings/Plans";
import AdminApp from "./pages/admin";
import LandingPage from "./pages/Landing";
import { DataDeletionPage, PrivacyPage } from "./pages/Legal";
import LoginPage from "./pages/Login";
import SignUpPage from "./pages/SignUp";

function Splash() {
  return (
    <div className="grid h-full place-items-center" role="status" aria-label="Loading">
      <Mark className="size-10 animate-pulse" />
    </div>
  );
}

function RequireAuth({ children }: { children: ReactNode }) {
  const { me, loading } = useAuth();
  if (loading) return <Splash />;
  return me ? <>{children}</> : <Navigate to="/login" replace />;
}

function GuestOnly({ children }: { children: ReactNode }) {
  const { me, loading } = useAuth();
  if (loading) return <Splash />;
  return me ? <Navigate to="/chat" replace /> : <>{children}</>;
}

function ChatRoute() {
  const { conversationId } = useParams();
  return <ChatPage key={conversationId ?? "new"} conversationId={conversationId ?? null} />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<GuestOnly><LandingPage /></GuestOnly>} />
      <Route path="/signup" element={<GuestOnly><SignUpPage /></GuestOnly>} />
      <Route path="/login" element={<GuestOnly><LoginPage /></GuestOnly>} />
      <Route path="/privacy" element={<PrivacyPage />} />
      <Route path="/data-deletion" element={<DataDeletionPage />} />
      <Route path="/admin/*" element={<AdminApp />} />
      <Route element={<RequireAuth><AppShell /></RequireAuth>}>
        <Route path="/chat" element={<ChatRoute />} />
        <Route path="/chat/:conversationId" element={<ChatRoute />} />
        <Route path="/settings" element={<Navigate to="/settings/general" replace />} />
        <Route path="/settings/general" element={<GeneralSettings />} />
        <Route path="/settings/connectors" element={<ConnectorsPage />} />
        <Route path="/settings/memory" element={<MemorySettings />} />
        <Route path="/settings/plans" element={<PlansSettings />} />
        <Route path="/settings/usage" element={<Navigate to="/settings/plans" replace />} />
        <Route path="/settings/organization" element={<OrganizationSettings />} />
        <Route path="/settings/members" element={<MembersSettings />} />
        <Route path="/connectors" element={<Navigate to="/settings/connectors" replace />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
