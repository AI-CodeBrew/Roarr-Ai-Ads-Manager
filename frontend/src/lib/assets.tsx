// Assets: what the agent makes (images, documents). They open in the panel beside the chat;
// the chat only shows a small card per asset.
import { createContext, useContext, useEffect, useState } from "react";
import type { Asset, AssetRef, Part } from "./api";

export interface OpenAsset {
  id: string;
  version: number | null; // null = latest
}

export const AssetContext = createContext<{
  open: OpenAsset | null;
  show: (id: string, version?: number | null) => void;
}>({ open: null, show: () => undefined });

export const useAssets = () => useContext(AssetContext);

/** Asset parts at the top level of a reply, in order. */
export function assetRefs(parts: Part[]): AssetRef[] {
  return parts.flatMap((p) => (p.type === "asset" ? [p.asset] : []));
}

/** One entry per asset, at its latest version in these refs, in first-seen order. */
export function latestRefs(refs: AssetRef[]): AssetRef[] {
  const out = new Map<string, AssetRef>();
  for (const r of refs) {
    const prev = out.get(r.id);
    if (!prev || r.version >= prev.version) out.set(r.id, prev ? { ...r } : r);
  }
  return [...out.values()];
}

/** Assets the server knows about, plus what just streamed in from a live run. Documents are edited in
 *  place (same version, new file), images get new versions; the last event for a version wins. */
export function mergeAssets(saved: Asset[], live: AssetRef[]): Asset[] {
  const byId = new Map(saved.map((a) => [a.id, { ...a, versions: [...a.versions] }]));
  for (const r of live) {
    const version = { version: r.version, file_id: r.file_id, url: r.url, content_type: r.content_type, filename: r.filename };
    const a = byId.get(r.id);
    if (!a) {
      byId.set(r.id, { id: r.id, kind: r.kind, title: r.title, current_version: r.version, versions: [version] });
      continue;
    }
    const i = a.versions.findIndex((v) => v.version === r.version);
    if (i < 0) {
      a.versions.push(version);
      a.versions.sort((x, y) => x.version - y.version);
    } else if (a.versions[i].file_id !== r.file_id) {
      a.versions[i] = { ...a.versions[i], ...version };
    }
    if (r.version >= a.current_version) {
      a.current_version = r.version;
      a.title = r.title;
    }
  }
  return [...byId.values()];
}

const textCache = new Map<string, string>();

/** The text of a document version (versions never change, so it's cached for the session). */
export function useAssetText(url: string | null): { text: string | null; error: string } {
  const [state, setState] = useState<{ url: string | null; text: string | null; error: string }>({
    url: null,
    text: null,
    error: "",
  });
  useEffect(() => {
    if (!url || textCache.has(url)) return;
    let cancelled = false;
    fetch(url, { credentials: "same-origin" })
      .then(async (r) => {
        if (!r.ok) throw new Error(r.status === 404 ? "This file is missing" : `Couldn't load it (${r.status})`);
        const text = await r.text();
        textCache.set(url, text);
        if (!cancelled) setState({ url, text, error: "" });
      })
      .catch((e: Error) => !cancelled && setState({ url, text: null, error: e.message }));
    return () => {
      cancelled = true;
    };
  }, [url]);
  if (!url) return { text: null, error: "" };
  if (textCache.has(url)) return { text: textCache.get(url)!, error: "" };
  return state.url === url ? { text: state.text, error: state.error } : { text: null, error: "" };
}

export async function assetText(url: string): Promise<string> {
  if (textCache.has(url)) return textCache.get(url)!;
  const r = await fetch(url, { credentials: "same-origin" });
  const text = await r.text();
  textCache.set(url, text);
  return text;
}
