// What the agent used across a chat ("Used in this session" in the progress panel), derived from the
// transcript parts, helpers included, so it updates live while the agent works.
import type { Part } from "./api";

type Subagent = Extract<Part, { type: "subagent" }>;

export interface SessionUsage {
  shopify: boolean;
  meta: boolean;
  sources: { url: string; domain: string }[]; // web pages searched or read, first seen first
  skills: string[];
  codeRuns: number;
  helpers: Subagent[];
}

const URL_RE = /https?:\/\/[^\s<>"')\]]+/g;
const SHOPIFY_RE = /\bshopify\.(query|raw|paginate)\(/;
const META_RE = /\bmeta\.(get|get_all|ad_account)\(/;

function domainOf(url: string): string | null {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return null;
  }
}

export function sessionUsage(parts: Part[]): SessionUsage {
  const usage: SessionUsage = { shopify: false, meta: false, sources: [], skills: [], codeRuns: 0, helpers: [] };
  const seen = new Set<string>();
  const addUrl = (url: string) => {
    const clean = url.replace(/[.,;:]+$/, "");
    const domain = domainOf(clean);
    if (!domain || seen.has(clean)) return;
    seen.add(clean);
    usage.sources.push({ url: clean, domain });
  };
  const walk = (list: Part[]) => {
    for (const p of list) {
      if (p.type === "subagent") {
        usage.helpers.push(p);
        walk(p.parts);
        continue;
      }
      if (p.type !== "tool") continue;
      const args = p.args ?? {};
      switch (p.name) {
        case "execute": {
          usage.codeRuns++;
          const code = typeof args.command === "string" ? args.command : "";
          if (SHOPIFY_RE.test(code)) usage.shopify = true;
          if (META_RE.test(code)) usage.meta = true;
          break;
        }
        case "shopify_write":
          usage.shopify = true;
          break;
        case "meta_write":
          usage.meta = true;
          break;
        case "web_search":
        case "web_fetch":
          if (Array.isArray(args.urls)) args.urls.forEach((u) => typeof u === "string" && addUrl(u));
          (p.output?.match(URL_RE) ?? []).forEach(addUrl);
          break;
        case "read_file": {
          const m = typeof args.file_path === "string" ? args.file_path.match(/^\/(?:creative-)?skills\/([^/]+)\//) : null;
          if (m && !usage.skills.includes(m[1])) usage.skills.push(m[1]);
          break;
        }
      }
    }
  };
  walk(parts);
  return usage;
}

export const hasUsage = (u: SessionUsage) =>
  u.shopify || u.meta || u.sources.length > 0 || u.skills.length > 0 || u.codeRuns > 0 || u.helpers.length > 0;
