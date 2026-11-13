import { useEffect, useState } from "react";
import { api, type WorkspaceUsage } from "../../lib/api";
import { useActiveWorkspace } from "../../lib/auth";
import { formatTokens, formatUsd } from "../../lib/format";
import { useModels } from "../../lib/models";
import { SettingsPage, SettingsSection, StatTile } from "../../components/settings/Settings";

export default function UsageSettings() {
  const ws = useActiveWorkspace();
  const { find } = useModels();
  const [usage, setUsage] = useState<WorkspaceUsage | null>(null);
  useEffect(() => {
    api<WorkspaceUsage>(`/workspaces/${ws.id}/usage`).then(setUsage).catch(() => undefined);
  }, [ws.id]);

  const byModel = [...(usage?.by_model_30d ?? [])].sort((a, b) => b.cost_usd - a.cost_usd);
  const top = Math.max(0, ...byModel.map((m) => m.cost_usd));

  return (
    <SettingsPage
      title="Usage & costs"
      description={`What the agent has cost in ${ws.name}. Estimates from list prices; your provider's bill is the source of truth.`}
    >
      <SettingsSection heading="Overview">
        <div className="grid gap-2.5 sm:grid-cols-3">
          <StatTile
            label="Cost, last 30 days"
            value={usage ? formatUsd(usage.cost_usd_30d) : "…"}
            note={
              usage
                ? `${formatUsd(usage.model_cost_usd_30d ?? 0)} on models, ${formatUsd(usage.tool_cost_usd_30d ?? 0)} on tools (web search, images)`
                : undefined
            }
          />
          <StatTile
            label="Agent runs, last 30 days"
            value={usage?.runs_30d ?? "…"}
            note="Each message, or resume after a question or approval, is a run."
          />
          <StatTile
            label="Cost, all time"
            value={usage ? formatUsd(usage.cost_usd_total) : "…"}
            note={usage?.runs_total != null ? `${usage.runs_total.toLocaleString()} runs in total` : undefined}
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
                  <th className="px-5 py-2.5 text-right font-medium">Cost</th>
                </tr>
              </thead>
              <tbody>
                {byModel.map((m) => (
                  <tr key={m.model} className="border-t border-line">
                    <td className="px-5 py-3">
                      <span className="font-medium">{find(m.model)?.name ?? m.model}</span>
                      {/* This model's cost against the costliest one */}
                      <span className="mt-1.5 block h-1 max-w-[220px] overflow-hidden rounded-full bg-stone" aria-hidden>
                        <span className="block h-full rounded-full bg-agent" style={{ width: `${top ? Math.max(2, (m.cost_usd / top) * 100) : 0}%` }} />
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right text-muted tabular-nums">{m.runs.toLocaleString()}</td>
                    <td className="hidden px-3 py-3 text-right text-muted tabular-nums sm:table-cell">
                      {formatTokens(m.input_tokens + m.output_tokens)}
                    </td>
                    <td className="px-5 py-3 text-right font-medium tabular-nums">{formatUsd(m.cost_usd)}</td>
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
