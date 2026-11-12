import { useEffect, useState } from "react";
import Markdown from "../../components/Markdown";
import { SaveButton, SettingsPage, SettingsSection, type SaveState } from "../../components/settings/Settings";
import { api, type MemoryFile } from "../../lib/api";
import { useActiveWorkspace } from "../../lib/auth";
import { formatDate } from "../../lib/format";

const ABOUT: Record<MemoryFile["name"], { title: string; description: string; empty: string }> = {
  "store-profile": {
    title: "Store profile",
    description:
      "What Roarr AI knows about your store: economics, customers, brand, competitors, ad account, tracking and the plan. Built by the strategy work (\"audit my store\") and read in every chat.",
    empty: "Not built yet. Ask Roarr AI to audit your store or build a growth plan, and it will write this.",
  },
  agents: {
    title: "Agent notes",
    description: "Preferences and lasting facts Roarr AI has been told to remember, such as your tone or what never to do. Read in every chat.",
    empty: "Nothing remembered yet. Tell Roarr AI something to remember and it will note it here.",
  },
};

function MemoryCard({ ws, file, onSaved }: { ws: string; file: MemoryFile; onSaved: (f: MemoryFile) => void }) {
  const about = ABOUT[file.name];
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(file.content);
  const [state, setState] = useState<SaveState>("idle");

  async function save() {
    setState("saving");
    try {
      const saved = await api<MemoryFile>(`/workspaces/${ws}/memory/${file.name}`, { method: "PUT", json: { content: text } });
      onSaved(saved);
      setEditing(false);
      setState("idle");
    } catch {
      setState("error");
    }
  }

  return (
    <div className="rounded-xl border border-hairline bg-canvas">
      <div className="flex items-start justify-between gap-4 px-5 pt-4">
        <div className="min-w-0">
          <p className="text-sm font-medium">{about.title}</p>
          <p className="mt-0.5 text-xs leading-relaxed text-faint">{about.description}</p>
        </div>
        {editing ? null : (
          <button
            type="button"
            onClick={() => {
              setText(file.content);
              setEditing(true);
            }}
            className="shrink-0 rounded-lg px-2.5 py-1 text-[13px] text-muted hover:bg-hover hover:text-ink"
          >
            Edit
          </button>
        )}
      </div>
      <div className="px-5 pt-3 pb-4">
        {editing ? (
          <>
            <textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={Math.min(24, Math.max(8, text.split("\n").length + 1))}
              aria-label={about.title}
              className="w-full rounded-lg border border-hairline bg-sidebar px-3 py-2.5 font-mono text-[12.5px] leading-relaxed outline-none focus:border-focus-form"
            />
            <div className="mt-2 flex items-center justify-end gap-2">
              <button type="button" onClick={() => setEditing(false)} className="rounded-lg px-3 py-1.5 text-[13px] text-muted hover:bg-hover hover:text-ink">
                Cancel
              </button>
              <SaveButton state={state} onClick={() => void save()} disabled={text === file.content} />
            </div>
          </>
        ) : file.exists ? (
          <div className="max-h-96 overflow-y-auto rounded-lg bg-sidebar px-4 py-3">
            <Markdown text={file.content} size="sm" />
          </div>
        ) : (
          <p className="rounded-lg bg-sidebar px-4 py-3 text-sm text-faint">{about.empty}</p>
        )}
        {file.exists && !editing ? (
          <p className="mt-2 text-xs text-faint">
            {file.path} · updated {formatDate(file.modified_at)}
          </p>
        ) : null}
      </div>
    </div>
  );
}

export default function MemorySettings() {
  const ws = useActiveWorkspace();
  const [files, setFiles] = useState<MemoryFile[] | null>(null);
  useEffect(() => {
    api<MemoryFile[]>(`/workspaces/${ws.id}/memory`).then(setFiles).catch(() => setFiles([]));
  }, [ws.id]);
  const order: MemoryFile["name"][] = ["store-profile", "agents"];

  return (
    <SettingsPage title="Memory" description={`What Roarr AI carries from chat to chat in ${ws.name}. You can read and correct it.`}>
      <SettingsSection heading="Workspace memory">
        {files === null ? <p className="text-sm text-faint">Loading…</p> : null}
        {order
          .map((n) => files?.find((f) => f.name === n))
          .filter((f): f is MemoryFile => !!f)
          .map((f) => (
            <MemoryCard key={f.name} ws={ws.id} file={f} onSaved={(saved) => setFiles((list) => list?.map((x) => (x.name === saved.name ? saved : x)) ?? null)} />
          ))}
      </SettingsSection>
    </SettingsPage>
  );
}
