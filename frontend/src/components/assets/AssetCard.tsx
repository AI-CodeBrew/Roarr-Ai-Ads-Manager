import { ChevronRight } from "lucide-react";
import type { AssetRef } from "../../lib/api";
import { useAssets } from "../../lib/assets";
import { AssetIcon, kindLabel } from "./AssetPanel";

/** The only trace of an asset in the chat: a small card that opens it in the panel. */
export default function AssetCard({ asset }: { asset: AssetRef }) {
  const { open, show } = useAssets();
  const active = open?.id === asset.id;
  const ext = asset.filename.split(".").pop()?.toUpperCase();
  return (
    <button
      type="button"
      onClick={() => show(asset.id, null)}
      aria-label={`Open ${asset.title}`}
      className={`group flex w-full max-w-[420px] items-center gap-3 rounded-xl border bg-canvas p-2 pr-3 text-left transition-colors hover:border-ink ${
        active ? "border-ink" : "border-hairline"
      }`}
    >
      <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-stone text-muted">
        <AssetIcon kind={asset.kind} className="size-[18px]" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium">{asset.title}</span>
        <span className="block text-xs text-faint">
          {kindLabel(asset.kind)}
          {ext ? ` · ${ext}` : ""}
          {asset.version > 1 ? ` · Version ${asset.version}` : ""}
        </span>
      </span>
      <ChevronRight className="size-4 shrink-0 text-faint transition group-hover:translate-x-0.5 group-hover:text-ink" />
    </button>
  );
}
