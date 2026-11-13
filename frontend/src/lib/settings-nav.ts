import { BarChart3, BookOpenText, Building2, Plug, UserRound, Users, type LucideIcon } from "lucide-react";

// Settings sections shown in the sidebar (settings mode) and their routes.
export const SETTINGS_SECTIONS: { heading: string; items: { id: string; label: string; to: string; icon: LucideIcon }[] }[] = [
  {
    heading: "Account",
    items: [{ id: "general", label: "Profile", to: "/settings/general", icon: UserRound }],
  },
  {
    heading: "Workspace",
    items: [
      { id: "connectors", label: "Integrations", to: "/settings/connectors", icon: Plug },
      { id: "memory", label: "Knowledge", to: "/settings/memory", icon: BookOpenText },
      { id: "usage", label: "Usage & costs", to: "/settings/usage", icon: BarChart3 },
    ],
  },
  {
    heading: "Team",
    items: [
      { id: "organization", label: "Organization", to: "/settings/organization", icon: Building2 },
      { id: "members", label: "Team members", to: "/settings/members", icon: Users },
    ],
  },
];

const BACK_KEY = "roarr.preSettingsPath";

/** Where "Back" in settings goes: the page you opened settings from. */
export function rememberPreSettingsPath(path: string) {
  if (path.startsWith("/settings")) return;
  try {
    sessionStorage.setItem(BACK_KEY, path);
  } catch {
    /* falls back to /chat */
  }
}

export function preSettingsPath(): string {
  try {
    return sessionStorage.getItem(BACK_KEY) || "/chat";
  } catch {
    return "/chat";
  }
}
