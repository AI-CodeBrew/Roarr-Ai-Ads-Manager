import { useEffect, useState } from "react";
import { api, type Member } from "../../lib/api";
import { useActiveWorkspace, useAuth } from "../../lib/auth";
import { formatDate } from "../../lib/format";
import { RoleBadge, SettingsPage, SettingsSection } from "../../components/settings/Settings";

export default function MembersSettings() {
  const ws = useActiveWorkspace();
  const { me } = useAuth();
  const [members, setMembers] = useState<Member[] | null>(null);
  useEffect(() => {
    api<Member[]>(`/workspaces/${ws.id}/members`).then(setMembers).catch(() => setMembers([]));
  }, [ws.id]);

  return (
    <SettingsPage title="Members" description={`People who can work in ${ws.name}.`}>
      <SettingsSection heading={members ? `${members.length} ${members.length === 1 ? "member" : "members"}` : "Members"}>
        <div className="overflow-hidden rounded-xl border border-hairline bg-canvas">
          {members === null ? <p className="px-5 py-4 text-sm text-faint">Loading…</p> : null}
          {members?.map((m, i) => (
            <div key={m.id} className={`flex items-center gap-3 px-5 py-3.5 ${i ? "border-t border-hairline" : ""}`}>
              <span className="grid size-8 shrink-0 place-items-center rounded-full bg-near text-xs font-medium text-white">
                {m.name.trim().charAt(0).toUpperCase()}
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">
                  {m.name}
                  {m.id === me?.user.id ? <span className="ml-1.5 text-xs font-normal text-faint">(you)</span> : null}
                </p>
                <p className="truncate text-xs text-faint">{m.email}</p>
              </div>
              <span className="hidden text-xs text-faint sm:block">Joined {formatDate(m.joined_at)}</span>
              <RoleBadge role={m.role} />
            </div>
          ))}
        </div>
        <p className="text-xs text-faint">Inviting teammates isn't available yet.</p>
      </SettingsSection>
    </SettingsPage>
  );
}
