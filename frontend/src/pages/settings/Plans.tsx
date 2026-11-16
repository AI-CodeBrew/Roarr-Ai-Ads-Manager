import { useEffect, useState } from "react";
import { api, type WorkspaceUsage } from "../../lib/api";
import { useActiveWorkspace } from "../../lib/auth";
import { formatCredits, formatTokens } from "../../lib/format";
import { useModels } from "../../lib/models";
import { SettingsPage, SettingsSection, StatTile } from "../../components/settings/Settings";

export default function PlansSettings() {
  const ws = useActiveWorkspace();
  const { find } = useModels();
  const [usage, setUsage] = useState<WorkspaceUsage | null>(null);
  useEffect(() => {
    api<WorkspaceUsage>(`/workspaces/${ws.id}/usage`).then(setUsage).catch(() => undefined);
  }, [ws.id]);

  const byModel = [...(usage?.by_model_30d ?? [])].sort((a, b) => b.credits - a.credits);
  const top = Math.max(0, ...byModel.map((m) => m.credits));
  const granted = usage?.credits_granted ?? 0;
  const used = usage?.credits_used ?? 0;
  const remaining = usage?.credits_remaining ?? 0;
  const pct = granted > 0 ? Math.min(100, Math.max(0, (used / granted) * 100)) : 0;

  return (
    <SettingsPage
      title="Plans"
      description="Your credit allotment and how much this workspace has used. Credits are deducted as the agent works."
    >
      <SettingsSection heading="Your credits">
        <div className="grid gap-2.5 sm:grid-cols-3">
          <StatTile label="Credits given" value={usage ? formatCredits(granted) : "…"} note="Allotted by Roarr" />
          <StatTile
            label="Credits used"
            value={usage ? formatCredits(used) : "…"}
            note={usage ? `${formatCredits(usage.credits_used_30d)} in the last 30 days` : undefined}
          />
          <StatTile
            label="Credits left"
            value={usage ? formatCredits(remaining) : "…"}
            note={remaining <= 0 && usage ? "Contact support if you need more" : undefined}
          />
        </div>
        {usage && granted > 0 ? (
          <div className="mt-4">
            <div className="mb-1.5 flex justify-between text-[12px] text-muted">
              <span>Usage</span>
              <span className="tabular-nums">
                {formatCredits(used)} / {formatCredits(granted)}
              </span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-stone" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
              <div
                className={`h-full rounded-full transition-[width] ${remaining <= 0 ? "bg-danger" : pct > 85 ? "bg-warn" : "bg-agent"}`}
                style={{ width: `${Math.max(pct, used ? 2 : 0)}%` }}
              />
            </div>
          </div>
        ) : null}
      </SettingsSection>

      <SettingsSection heading="Workspace activity">
        <div className="grid gap-2.5 sm:grid-cols-2">
          <StatTile
            label="Credits used, last 30 days"
            value={usage ? formatCredits(usage.credits_used_30d) : "…"}
            note="Across everyone in this workspace"
          />
          <StatTile
            label="Agent runs, last 30 days"
            value={usage?.runs_30d ?? "…"}
            note="Each message, or resume after a question or approval, is a run."
          />
        </div>
      </SettingsSection>

      {byModel.length ? (
        <SettingsSection heading="By model, last 30 days">
          <div className="overflow-hidden rounded-xl border border-line bg-canvas shadow-card">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-paper text-left text-[12px] text-muted">
                  <th className="px-5 py-2.5 font-medium">Model</th>
                  <th className="px-3 py-2.5 text-right font-medium">Runs</th>
                  <th className="hidden px-3 py-2.5 text-right font-medium sm:table-cell">Tokens</th>
                  <th className="px-5 py-2.5 text-right font-medium">Credits</th>
                </tr>
              </thead>
              <tbody>
                {byModel.map((m) => (
                  <tr key={m.model} className="border-t border-line">
                    <td className="px-5 py-3">
                      <span className="font-medium">{find(m.model)?.name ?? m.model}</span>
                      <span className="mt-1.5 block h-1 max-w-[220px] overflow-hidden rounded-full bg-stone" aria-hidden>
                        <span className="block h-full rounded-full bg-agent" style={{ width: `${top ? Math.max(2, (m.credits / top) * 100) : 0}%` }} />
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right text-muted tabular-nums">{m.runs.toLocaleString()}</td>
                    <td className="hidden px-3 py-3 text-right text-muted tabular-nums sm:table-cell">
                      {formatTokens(m.input_tokens + m.output_tokens)}
                    </td>
                    <td className="px-5 py-3 text-right font-medium tabular-nums">{formatCredits(m.credits)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SettingsSection>
      ) : null}
    </SettingsPage>
  );
}
