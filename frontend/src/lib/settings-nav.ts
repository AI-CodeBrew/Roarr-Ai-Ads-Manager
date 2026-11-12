// Settings sections shown in the sidebar (settings mode) and their routes.
export const SETTINGS_SECTIONS: { heading: string; items: { id: string; label: string; to: string }[] }[] = [
  {
    heading: "Account",
    items: [{ id: "general", label: "General", to: "/settings/general" }],
  },
  {
    heading: "Workspace",
    items: [
      { id: "connectors", label: "Connectors", to: "/settings/connectors" },
      { id: "memory", label: "Memory", to: "/settings/memory" },
      { id: "usage", label: "Usage", to: "/settings/usage" },
    ],
  },
  {
    heading: "Team",
    items: [
      { id: "organization", label: "Organization", to: "/settings/organization" },
      { id: "members", label: "Members", to: "/settings/members" },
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
