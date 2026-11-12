import { Check, ChevronDown, ChevronLeft, ChevronRight, Copy, Download, FileText, Film, ImageIcon, Loader2, Minus, Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Asset } from "../../lib/api";
import { assetText, useAssetText } from "../../lib/assets";
import Markdown from "../Markdown";

export function AssetIcon({ kind, className = "size-4" }: { kind: Asset["kind"]; className?: string }) {
  if (kind === "image") return <ImageIcon className={className} />;
  if (kind === "video") return <Film className={className} />;
  return <FileText className={className} />;
}

export const kindLabel = (kind: Asset["kind"]) => (kind === "image" ? "Image" : kind === "video" ? "Video" : "Document");

function IconButton({
  label,
  onClick,
  href,
  disabled,
  children,
}: {
  label: string;
  onClick?: () => void;
  href?: string;
  disabled?: boolean;
  children: React.ReactNode;
}) {
  const cls = "grid size-8 place-items-center rounded-md text-muted hover:bg-stone hover:text-ink disabled:opacity-40 disabled:hover:bg-transparent";
  return href ? (
    <a href={href} className={cls} title={label} aria-label={label} download>
      {children}
    </a>
  ) : (
    <button type="button" onClick={onClick} disabled={disabled} className={cls} title={label} aria-label={label}>
      {children}
    </button>
  );
}

/** Pick another asset from this chat. */
function AssetMenu({ assets, current, onSelect }: { assets: Asset[]; current: Asset; onSelect: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const escape = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);
  const many = assets.length > 1;
  return (
    <div ref={ref} className="relative min-w-0">
      <button
        type="button"
        disabled={!many}
        onClick={() => setOpen((o) => !o)}
        aria-expanded={many ? open : undefined}
        aria-label={many ? "Switch asset" : undefined}
        className="flex max-w-full min-w-0 items-center gap-2 rounded-md px-2 py-1 text-left enabled:hover:bg-stone"
      >
        <span className="shrink-0 text-faint">
          <AssetIcon kind={current.kind} />
        </span>
        <span className="truncate text-sm font-medium">{current.title}</span>
        {many ? <ChevronDown className="size-3.5 shrink-0 text-faint" /> : null}
      </button>
      {open ? (
        <ul className="absolute top-full left-0 z-20 mt-1 max-h-80 w-72 overflow-y-auto rounded-lg border border-hairline bg-canvas p-1 shadow-lg">
          {assets.map((a) => (
            <li key={a.id}>
              <button
                type="button"
                onClick={() => {
                  onSelect(a.id);
                  setOpen(false);
                }}
                className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm hover:bg-stone ${
                  a.id === current.id ? "bg-stone" : ""
                }`}
              >
                <span className="shrink-0 text-faint">
                  <AssetIcon kind={a.kind} />
                </span>
                <span className="min-w-0 flex-1 truncate">{a.title}</span>
                <span className="shrink-0 text-xs text-faint">
                  {kindLabel(a.kind)}
                  {a.current_version > 1 ? ` · v${a.current_version}` : ""}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

const TEXT_SIZES = [10, 11, 12, 13, 15, 16, 18, 20, 24];
const TEXT_SIZE_KEY = "roarr.assetTextSize";

function readTextSize() {
  try {
    const saved = Number(localStorage.getItem(TEXT_SIZE_KEY));
    if (TEXT_SIZES.includes(saved)) return saved;
  } catch {
    /* keep the default size */
  }
  return 16;
}

function DocumentView({ url, textSize }: { url: string; textSize: number }) {
  const { text, error } = useAssetText(url);
  if (error) return <p className="px-5 py-6 text-sm text-danger sm:px-8">{error}</p>;
  if (text == null)
    return (
      <p className="flex items-center gap-2 px-8 py-7 text-sm text-faint">
        <Loader2 className="spin size-4" /> Loading…
      </p>
    );
  return (
    <div className="mx-auto max-w-[720px] px-5 py-6 sm:px-8 sm:py-7" style={{ fontSize: textSize }}>
      <Markdown text={text} size="doc" />
    </div>
  );
}

function ImageView({ url, title, prompt }: { url: string; title: string; prompt?: string }) {
  const [loaded, setLoaded] = useState(false);
  return (
    <div className="flex min-h-full flex-col">
      <div className="grid flex-1 place-items-center bg-stone/60 p-6">
        {!loaded ? <Loader2 className="spin col-start-1 row-start-1 size-5 text-faint" /> : null}
        <img
          key={url}
          src={url}
          alt={title}
          onLoad={() => setLoaded(true)}
          className={`col-start-1 row-start-1 max-h-[calc(100vh-220px)] max-w-full rounded-lg object-contain shadow-sm transition-opacity ${
            loaded ? "opacity-100" : "opacity-0"
          }`}
        />
      </div>
      {prompt ? (
        <div className="border-t border-hairline px-5 py-3">
          <p className="mb-0.5 text-xs text-faint">Prompt</p>
          <p className="line-clamp-4 text-sm text-muted">{prompt}</p>
        </div>
      ) : null}
    </div>
  );
}

function VideoView({ url, prompt }: { url: string; prompt?: string }) {
  return (
    <div className="flex min-h-full flex-col">
      <div className="grid flex-1 place-items-center bg-stone/60 p-6">
        <video
          key={url}
          src={url}
          controls
          playsInline
          preload="metadata"
          className="max-h-[calc(100vh-220px)] max-w-full rounded-lg bg-near shadow-sm"
        />
      </div>
      {prompt ? (
        <div className="border-t border-hairline px-5 py-3">
          <p className="mb-0.5 text-xs text-faint">Prompt</p>
          <p className="line-clamp-4 text-sm text-muted">{prompt}</p>
        </div>
      ) : null}
    </div>
  );
}

/** The panel beside the chat where assets open: one asset at a time, any version. */
export default function AssetPanel({
  assets,
  assetId,
  version,
  onSelect,
  onVersion,
  onClose,
}: {
  assets: Asset[];
  assetId: string;
  version: number | null;
  onSelect: (id: string) => void;
  onVersion: (v: number) => void;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [textSize, setTextSize] = useState(readTextSize);
  useEffect(() => {
    try {
      localStorage.setItem(TEXT_SIZE_KEY, String(textSize));
    } catch {
      /* the size still applies for this session */
    }
  }, [textSize]);
  const asset = assets.find((a) => a.id === assetId);
  if (!asset) return null;
  const versions = asset.versions;
  const shown = versions.find((v) => v.version === (version ?? asset.current_version)) ?? versions[versions.length - 1];
  if (!shown) return null;
  const index = versions.indexOf(shown);
  const isDoc = asset.kind === "document";

  async function copy() {
    await navigator.clipboard.writeText(await assetText(shown.url)).catch(() => undefined);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  }

  return (
    <aside
      aria-label="Asset"
      className="flex min-h-0 w-full flex-1 flex-col overflow-hidden rounded-2xl border border-hairline bg-canvas shadow-[0_16px_48px_rgba(23,23,28,0.14)]"
    >
      <header className="flex h-[52px] shrink-0 items-center gap-1 border-b border-hairline pr-2 pl-2">
        <div className="min-w-[110px] flex-1">
          <AssetMenu assets={assets} current={asset} onSelect={onSelect} />
        </div>
        {versions.length > 1 ? (
          <div className="flex shrink-0 items-center text-xs text-muted" aria-label="Versions">
            <IconButton label="Previous version" disabled={index === 0} onClick={() => onVersion(versions[index - 1].version)}>
              <ChevronLeft className="size-4" />
            </IconButton>
            <span className="tabular-nums whitespace-nowrap">
              v{shown.version} of {versions.length}
            </span>
            <IconButton
              label="Next version"
              disabled={index === versions.length - 1}
              onClick={() => onVersion(versions[index + 1].version)}
            >
              <ChevronRight className="size-4" />
            </IconButton>
          </div>
        ) : null}
        {isDoc ? (
          <div className="flex shrink-0 items-center" aria-label="Text size">
            <IconButton label="Smaller text" disabled={textSize === TEXT_SIZES[0]} onClick={() => setTextSize(TEXT_SIZES[TEXT_SIZES.indexOf(textSize) - 1])}>
              <Minus className="size-4" />
            </IconButton>
            <IconButton
              label="Larger text"
              disabled={textSize === TEXT_SIZES[TEXT_SIZES.length - 1]}
              onClick={() => setTextSize(TEXT_SIZES[TEXT_SIZES.indexOf(textSize) + 1])}
            >
              <Plus className="size-4" />
            </IconButton>
          </div>
        ) : null}
        {isDoc ? (
          <IconButton label={copied ? "Copied" : "Copy"} onClick={copy}>
            {copied ? <Check className="size-4 text-accent" /> : <Copy className="size-4" />}
          </IconButton>
        ) : null}
        <IconButton label="Download" href={`${shown.url}?download=true`}>
          <Download className="size-4" />
        </IconButton>
        <IconButton label="Close" onClick={onClose}>
          <X className="size-4" />
        </IconButton>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {isDoc ? (
          <DocumentView url={shown.url} textSize={textSize} />
        ) : asset.kind === "video" ? (
          <VideoView url={shown.url} prompt={shown.prompt} />
        ) : (
          <ImageView url={shown.url} title={asset.title} prompt={shown.prompt} />
        )}
      </div>
    </aside>
  );
}
