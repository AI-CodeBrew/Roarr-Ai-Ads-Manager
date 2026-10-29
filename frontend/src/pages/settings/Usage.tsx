import { useEffect, useState } from "react";
import { api, type WorkspaceUsage } from "../../lib/api";
import { useActiveWorkspace } from "../../lib/auth";
import { formatTokens, formatUsd } from "../../lib/format";
import { useModels } from "../../lib/models";
import { SettingsPage, SettingsRow, SettingsSection, Value } from "../../components/settings/Settings";

export default function UsageSettings() {
  const ws = useActiveWorkspace();
  const { find } = useModels();
  const [usage, setUsage] = useState<WorkspaceUsage | null>(null);
  useEffect(() => {
    api<WorkspaceUsage>(`/workspaces/${ws.id}/usage`).then(setUsage).catch(() => undefined);
  }, [ws.id]);

  return (
    <SettingsPage
      title="Usage"
      description={`What the agent has cost in ${ws.name}. Estimates from list prices; your provider's bill is the source of truth.`}
    >
      <SettingsSection heading="Last 30 days">
        <SettingsRow
          title="Estimated cost"
          description={
            usage
              ? `${formatUsd(usage.model_cost_usd_30d ?? 0)} on models, ${formatUsd(usage.tool_cost_usd_30d ?? 0)} on tools (web search, images)`
              : undefined
          }
          action={<span className="text-lg tabular-nums">{usage ? formatUsd(usage.cost_usd_30d) : "…"}</span>}
        />
        <SettingsRow title="Agent runs" description="Each message (or resume after a question or approval) is a run." action={<Value>{usage?.runs_30d ?? "…"}</Value>} />
      </SettingsSection>
      {usage?.by_model_30d?.length ? (
        <SettingsSection heading="By model, last 30 days">
          <div className="overflow-hidden rounded-xl border border-hairline bg-canvas">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-faint">
                  <th className="px-5 py-2.5 font-normal">Model</th>
                  <th className="px-3 py-2.5 text-right font-normal">Runs</th>
                  <th className="hidden px-3 py-2.5 text-right font-normal sm:table-cell">Tokens</th>
                  <th className="px-5 py-2.5 text-right font-normal">Cost</th>
                </tr>
              </thead>
              <tbody>
                {usage.by_model_30d.map((m) => (
                  <tr key={m.model} className="border-t border-hairline">
                    <td className="px-5 py-3">{find(m.model)?.name ?? m.model}</td>
                    <td className="px-3 py-3 text-right tabular-nums text-muted">{m.runs}</td>
                    <td className="hidden px-3 py-3 text-right tabular-nums text-muted sm:table-cell">
                      {formatTokens(m.input_tokens + m.output_tokens)}
                    </td>
                    <td className="px-5 py-3 text-right tabular-nums">{formatUsd(m.cost_usd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SettingsSection>
      ) : null}
      <SettingsSection heading="All time">
        <SettingsRow
          title="Estimated cost"
          description={usage?.runs_total != null ? `${usage.runs_total} runs` : undefined}
          action={<Value>{usage ? formatUsd(usage.cost_usd_total) : "…"}</Value>}
        />
      </SettingsSection>
    </SettingsPage>
  );
}
