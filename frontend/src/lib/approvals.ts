// Turns a paused write (shopify_write / meta_write) into what the merchant needs to decide on:
// what changes, from what to what, why, and what it costs or shows customers. The agent fills these
// in plain words; when it didn't (or for another tool), they're read from the request itself.
import type { ActionRequest } from "./api";

export interface ChangeRow {
  item: string;
  field: string;
  before: string | null;
  after: string;
  isNew?: boolean; // something created, not changed
}

export interface Described {
  platform: "shopify" | "meta" | "other";
  title: string;
  reason: string;
  impact: string;
  changes: ChangeRow[];
  technical: string;
}

const str = (v: unknown) => (typeof v === "string" ? v.trim() : "");

function short(v: unknown): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "string") return v.length > 120 ? `${v.slice(0, 117)}…` : v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  const json = JSON.stringify(v);
  return json.length > 120 ? `${json.slice(0, 117)}…` : json;
}

function humanize(key: string): string {
  const words = key
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .replace(/[_-]+/g, " ")
    .toLowerCase()
    .trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function technical(name: string, args: Record<string, unknown>): string {
  if (name === "shopify_write") {
    const vars = args.variables ? `\n\nvariables: ${JSON.stringify(args.variables, null, 2)}` : "";
    return `${str(args.mutation)}${vars}`;
  }
  if (name === "meta_write") return `${str(args.method)} ${str(args.path)}\n${JSON.stringify(args.params ?? {}, null, 2)}`;
  const { reason: _r, summary: _s, changes: _c, impact: _i, ...rest } = args;
  return JSON.stringify(rest, null, 2);
}

function given(args: Record<string, unknown>): ChangeRow[] {
  if (!Array.isArray(args.changes)) return [];
  return args.changes
    .filter((c): c is Record<string, unknown> => !!c && typeof c === "object")
    .map((c) => ({
      item: str(c.item),
      field: str(c.field),
      before: str(c.before) || null,
      after: str(c.after),
      isNew: !str(c.before),
    }))
    .filter((c) => c.item || c.after);
}

const META_STATUS: Record<string, string> = { ACTIVE: "On", PAUSED: "Paused", ARCHIVED: "Archived", DELETED: "Deleted" };
const META_EDGE: Record<string, string> = { campaigns: "campaign", adsets: "ad set", ads: "ad", adcreatives: "ad creative" };

/** A Meta request read as plain words (used when the agent didn't describe it). */
function readMeta(args: Record<string, unknown>): { title: string; changes: ChangeRow[] } {
  const method = str(args.method).toUpperCase();
  const path = str(args.path).replace(/^\/+/, "");
  const params = (args.params && typeof args.params === "object" ? args.params : {}) as Record<string, unknown>;
  const edge = path.split("/").pop() ?? "";
  const creating = META_EDGE[edge];
  const item = creating ? `New ${creating}${params.name ? ` '${short(params.name)}'` : ""}` : `Meta item ${path}`;
  if (method === "DELETE") return { title: `Delete ${item}`, changes: [{ item, field: "Status", before: null, after: "Deleted" }] };
  const changes = Object.entries(params).map(([key, value]): ChangeRow => {
    const isNew = !!creating;
    if (key === "status") return { item, field: "Status", before: null, after: META_STATUS[String(value)] ?? short(value), isNew };
    if (/_budget$|^bid_amount$/.test(key) && Number.isFinite(Number(value)))
      return {
        item,
        field: humanize(key),
        before: null,
        after: `${(Number(value) / 100).toLocaleString(undefined, { maximumFractionDigits: 2 })} (account currency)`,
        isNew,
      };
    return { item, field: humanize(key), before: null, after: short(value), isNew };
  });
  const status = str(params.status);
  const title = creating
    ? `Create a ${creating}${params.name ? ` '${short(params.name)}'` : ""}`
    : status === "PAUSED"
      ? `Pause ${item}`
      : status === "ACTIVE"
        ? `Turn on ${item}`
        : `Update ${item}`;
  return { title, changes };
}

/** A Shopify mutation read as plain words (used when the agent didn't describe it). */
function readShopify(args: Record<string, unknown>): { title: string; changes: ChangeRow[] } {
  const body = str(args.mutation);
  const op = body.slice(body.indexOf("{") + 1).match(/([A-Za-z_]\w*)\s*\(/)?.[1] ?? "";
  const title = op ? humanize(op) : "Change the store";
  const changes: ChangeRow[] = [];
  const walk = (prefix: string, value: unknown, depth: number) => {
    if (changes.length >= 8) return;
    if (value && typeof value === "object" && !Array.isArray(value) && depth < 2) {
      for (const [k, v] of Object.entries(value)) walk(prefix ? `${prefix} ${k}` : k, v, depth + 1);
      return;
    }
    if (/(^|\s)id$/i.test(prefix)) return;
    changes.push({ item: title, field: humanize(prefix), before: null, after: short(value), isNew: /create/i.test(op) });
  };
  walk("", args.variables ?? {}, 0);
  return { title, changes };
}

export function describeAction(action: ActionRequest): Described {
  const args = action.args ?? {};
  const platform = action.name === "shopify_write" ? "shopify" : action.name === "meta_write" ? "meta" : "other";
  const read = platform === "meta" ? readMeta(args) : platform === "shopify" ? readShopify(args) : null;
  const changes = given(args);
  return {
    platform,
    title: str(args.summary) || read?.title || humanize(action.name),
    reason: str(args.reason),
    impact: str(args.impact),
    changes: changes.length ? changes : (read?.changes ?? []),
    technical: technical(action.name, args),
  };
}
