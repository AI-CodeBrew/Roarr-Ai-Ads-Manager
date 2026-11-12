import { Layers, ListChecks, MessageCircleQuestion } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useOutletContext } from "react-router-dom";
import type { ShellContext } from "../components/AppShell";
import AssetPanel from "../components/assets/AssetPanel";
import ApprovalCard from "../components/chat/ApprovalCard";
import { MessageAttachments } from "../components/chat/Attachments";
import Composer, { type ComposerHandle } from "../components/chat/Composer";
import QuestionCard from "../components/chat/QuestionCard";
import ModelPicker from "../components/chat/ModelPicker";
import { Parts } from "../components/chat/Parts";
import PlanPanel, { collectSubagents } from "../components/chat/PlanPanel";
import UsagePill, { type ChatStats } from "../components/UsageCard";
import {
  api,
  ApiError,
  type Connector,
  type ConversationDetail,
  type Attachment,
  type ConversationSummary,
  type Message,
  type Part,
  type Run,
} from "../lib/api";
import { AssetContext, assetRefs, mergeAssets, type OpenAsset } from "../lib/assets";
import { useWorkspaceId } from "../lib/auth";
import { pickModel, useModels } from "../lib/models";
import { hasUsage, sessionUsage } from "../lib/session";
import { useRunStream } from "../lib/useRunStream";

const ASSET_MIN = 280;
const ASSET_MAX = 640;
const ASSET_DEFAULT = 380;
const ASSET_WIDTH_KEY = "roarr.assetPanelWidth";

/** Keep a usable chat column: sidebar plus a minimum chat width. */
function assetWidthBounds() {
  const room = window.innerWidth - 264 - 440;
  return { min: ASSET_MIN, max: Math.max(ASSET_MIN, Math.min(ASSET_MAX, room)) };
}

function clampAssetWidth(width: number) {
  const { min, max } = assetWidthBounds();
  return Math.round(Math.min(max, Math.max(min, width)));
}

function readAssetWidth() {
  try {
    const saved = Number(localStorage.getItem(ASSET_WIDTH_KEY));
    return clampAssetWidth(Number.isFinite(saved) && saved > 0 ? saved : ASSET_DEFAULT);
  } catch {
    return ASSET_DEFAULT;
  }
}

export default function ChatPage({ conversationId }: { conversationId: string | null }) {
  const ws = useWorkspaceId();
  const navigate = useNavigate();
  const { refreshConversations, refreshUsage, workspaceUsage } = useOutletContext<ShellContext>();
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [assetWidth, setAssetWidth] = useState(readAssetWidth);
  const [runId, setRunId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notFound, setNotFound] = useState(false);
  const models = useModels();
  const [chosenModel, setChosenModel] = useState<string | null>(null);
  const model = pickModel(models, chosenModel, detail?.model, models.remembered());

  function chooseModel(id: string) {
    setChosenModel(id);
    models.remember(id);
  }

  const load = useCallback(async () => {
    if (!conversationId) return;
    try {
      const d = await api<ConversationDetail>(`/workspaces/${ws}/conversations/${conversationId}`);
      setDetail(d);
      setRunId(d.active_run?.id ?? null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) setNotFound(true);
      else setError(e instanceof Error ? e.message : "Couldn't load this chat");
    }
  }, [ws, conversationId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const fit = () => setAssetWidth((w) => clampAssetWidth(w));
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(ASSET_WIDTH_KEY, String(assetWidth));
    } catch {
      /* the width still applies for this session */
    }
  }, [assetWidth]);

  const live = useRunStream(runId, () => {
    void load();
    refreshConversations();
    refreshUsage();
  });
  const running = !!live && !live.finished;

  const composer = useRef<ComposerHandle>(null);
  const [dropping, setDropping] = useState(false);

  async function send(text: string, attachments: Attachment[] = []) {
    setError("");
    try {
      let id = conversationId;
      if (!id)
        id = (await api<ConversationSummary>(`/workspaces/${ws}/conversations`, { method: "POST", json: {} })).id;
      const res = await api<{ message: Message; run: Run }>(`/workspaces/${ws}/conversations/${id}/messages`, {
        method: "POST",
        json: { content: text, model, attachments: attachments.map((a) => a.file_id) },
      });
      refreshConversations();
      if (!conversationId) {
        navigate(`/chat/${id}`);
        return;
      }
      // A reply sent while questions were waiting answers them (the run resumes), so they're gone now.
      setDetail((d) => {
        if (!d) return d;
        const answered = d.messages.map((m) =>
          m.parts.some((p) => p.type === "question" && p.status === "pending")
            ? { ...m, parts: m.parts.map((p) => (p.type === "question" && p.status === "pending" ? { ...p, status: "replied" as const } : p)) }
            : m,
        );
        return { ...d, messages: [...answered, res.message], pending_questions: [] };
      });
      setRunId(res.run.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't send the message");
    }
  }

  async function stop() {
    if (runId) await api(`/runs/${runId}/cancel`, { method: "POST" }).catch(() => undefined);
  }

  // Keep the view pinned to the bottom while streaming, unless the user scrolled up.
  const scroller = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && pinned.current) el.scrollTop = el.scrollHeight;
  });

  // Cost + context (top-left pill): finished runs from the server, plus the live run's running totals.
  const liveUsage = live && !live.finished ? live.transcript.usage : null;
  const modelWindow = models.find(model)?.context_window ?? null;
  const stats = useMemo<ChatStats | null>(() => {
    if (!conversationId) return null;
    const base = detail?.usage;
    const contextTokens = liveUsage?.context_tokens || base?.context_tokens || 0;
    return {
      costUsd: (base?.cost_usd ?? 0) + (liveUsage?.cost_usd ?? 0),
      inputTokens: (base?.input_tokens ?? 0) + (liveUsage?.input_tokens ?? 0),
      outputTokens: (base?.output_tokens ?? 0) + (liveUsage?.output_tokens ?? 0),
      modelCalls: (base?.model_calls ?? 0) + (liveUsage?.model_calls ?? 0),
      contextTokens,
      contextWindow: liveUsage?.context_window ?? base?.context_window ?? modelWindow,
      live: running,
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- live.version: the transcript mutates in place
  }, [conversationId, detail?.usage, liveUsage, live?.version, running, modelWindow]);

  // Assets: open in the panel beside the chat. A new one (or a new version) from the live run opens
  // on its own; the chat only shows cards that reopen them.
  const liveRefs = useMemo(
    () => (live ? assetRefs(live.transcript.parts) : []),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- live.version: the transcript mutates in place
    [live, live?.version],
  );
  const assets = useMemo(() => mergeAssets(detail?.assets ?? [], liveRefs), [detail?.assets, liveRefs]);
  const [openAsset, setOpenAsset] = useState<OpenAsset | null>(null);
  const seenAssets = useRef(new Set<string>());
  useEffect(() => {
    let newest: string | null = null;
    for (const r of liveRefs) {
      const key = `${r.id}:${r.file_id}`; // a document edit replaces the file, same version
      if (!seenAssets.current.has(key)) {
        seenAssets.current.add(key);
        newest = r.id;
      }
    }
    if (newest) setOpenAsset({ id: newest, version: null });
  }, [liveRefs]);
  const assetCtx = useMemo(
    () => ({ open: openAsset, show: (id: string, version: number | null = null) => setOpenAsset({ id, version }) }),
    [openAsset],
  );
  const shownAsset = openAsset && assets.some((a) => a.id === openAsset.id) ? openAsset : null;

  // Progress panel: the plan plus what the agent used in this chat. It appears on its own when the
  // latest turn has a plan or helpers; closing it hides it for that turn only. The pill reopens it.
  const [dismissedTurn, setDismissedTurn] = useState<string | null>(null);
  const [pinnedOpen, setPinnedOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [connectors, setConnectors] = useState<Connector[]>([]);
  // Question cards the merchant closed to reply in the chat instead (by question id).
  const [closedQuestions, setClosedQuestions] = useState<Set<string>>(() => new Set());
  useEffect(() => {
    api<Connector[]>(`/workspaces/${ws}/connectors`).then(setConnectors).catch(() => undefined);
  }, [ws]);
  const liveParts = live && !detail?.messages.some((m) => m.run_id === runId && m.role === "assistant") ? live.transcript.parts : null;
  const usage = useMemo(
    () => sessionUsage([...(detail?.messages ?? []).flatMap((m) => (m.role === "assistant" ? m.parts : [])), ...(liveParts ?? [])]),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- live.version: the transcript mutates in place
    [detail?.messages, liveParts, live?.version],
  );

  if (notFound) {
    return <div className="grid flex-1 place-items-center text-muted">This chat doesn't exist or was deleted.</div>;
  }

  const messages = detail?.messages ?? [];
  const lastAssistant = [...messages].reverse().find((m) => m.role === "assistant");
  const todos =
    (live && !live.finished ? live.transcript.todos : null) ?? (running ? null : lastAssistant?.meta.todos) ?? null;
  const latestParts = live && !live.finished ? live.transcript.parts : (lastAssistant?.parts ?? []);
  const helpers = collectSubagents(latestParts);
  const autoProgress = !!todos?.length || helpers.length > 0;
  const hasProgress = autoProgress || hasUsage(usage);
  const turnKey = (live && !live.finished ? runId : lastAssistant?.run_id) ?? null;
  const showPanel = hasProgress && (pinnedOpen || (autoProgress && dismissedTurn !== turnKey));
  const progressLabel = todos?.length
    ? `${todos.filter((t) => t.status === "completed").length}/${todos.length}`
    : "Progress";
  const shop = connectors.find((c) => c.provider === "shopify" && c.status === "connected");
  const meta = connectors.find((c) => c.provider === "meta" && c.status === "connected");
  const panel = (onClose: () => void) => (
    <PlanPanel
      todos={todos}
      usage={usage}
      shopDomain={shop?.config.shop_domain}
      adAccount={meta?.config.ad_account_id}
      onClose={onClose}
    />
  );
  function openProgress() {
    setOpenAsset(null);
    if (window.matchMedia("(min-width: 1024px)").matches) {
      setDismissedTurn(null);
      setPinnedOpen(true);
    } else setDrawerOpen(true);
  }
  function closeProgress() {
    setPinnedOpen(false);
    setDismissedTurn(turnKey);
  }
  const planVisible = showPanel && !shownAsset;
  const latestAsset = [...assets].sort((a, b) => (b.updated_at ?? "~").localeCompare(a.updated_at ?? "~"))[0];
  const assetPanel = shownAsset ? (
    <AssetPanel
      assets={assets}
      assetId={shownAsset.id}
      version={shownAsset.version}
      onSelect={(id) => setOpenAsset({ id, version: null })}
      onVersion={(version) => setOpenAsset({ id: shownAsset.id, version })}
      onClose={() => setOpenAsset(null)}
    />
  ) : null;
  // A reply can span several runs: paused for a question or an approval, then resumed. Show it as one.
  const turns = buildTurns(messages);
  const showLive = !!live && !(live.finished && messages.some((m) => m.run_id === runId && m.role === "assistant"));
  const liveContinues = showLive && turns[turns.length - 1]?.kind === "assistant";
  const approvals = running ? [] : (detail?.pending_approvals ?? []);
  const questions = running ? [] : (detail?.pending_questions ?? []);
  const question = questions[0];
  const questionClosed = !!question && closedQuestions.has(question.id);
  const waiting = approvals.length > 0 || (!!question && !questionClosed);
  const empty = !conversationId || (detail && messages.length === 0 && !running);

  return (
    <AssetContext.Provider value={assetCtx}>
      <div className="relative flex min-h-0 flex-1">
        <div
          className="relative flex min-w-0 flex-1 flex-col"
          onDragOver={(e) => {
            if (waiting || !e.dataTransfer.types.includes("Files")) return;
            e.preventDefault();
            setDropping(true);
          }}
          onDragLeave={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDropping(false);
          }}
          onDrop={(e) => {
            setDropping(false);
            if (waiting || !e.dataTransfer.files.length) return;
            e.preventDefault();
            composer.current?.addFiles(e.dataTransfer.files);
          }}
        >
          {dropping ? (
            <div className="pointer-events-none absolute inset-3 z-30 grid place-items-center rounded-2xl border-2 border-dashed border-link bg-wash/80 text-[15px] text-link">
              Drop images or videos to attach them
            </div>
          ) : null}
          {stats ? (
            <div className="absolute top-3 left-3 z-10">
              <UsagePill chat={stats} workspace={workspaceUsage} />
            </div>
          ) : null}
          <div
            ref={scroller}
            className="min-h-0 flex-1 overflow-y-auto"
            onScroll={(e) => {
              const el = e.currentTarget;
              pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
            }}
          >
            <div className="mx-auto max-w-[760px] px-5 pt-8 pb-6">
              {empty ? (
                <div className="pt-[18vh]">
                  <h1 className="font-display text-[48px] leading-none font-normal tracking-[-0.96px] sm:text-[60px] sm:tracking-[-1.2px]">
                    What should we work on?
                  </h1>
                  <p className="mt-5 max-w-lg text-lg leading-[1.4] text-muted">
                    Roarr AI reads your connected store and ad account, researches the web, plans multi-step work with helper
                    agents, and asks before changing anything.
                  </p>
                </div>
              ) : null}

              <div className="space-y-7">
                {turns.map((t, i) =>
                  t.kind === "user" ? (
                    <UserMessage key={t.message.id} message={t.message} />
                  ) : (
                    <AssistantTurn
                      key={t.key}
                      messages={t.messages}
                      parts={liveContinues && i === turns.length - 1 ? mergeParts(t.parts, live!.transcript.parts) : t.parts}
                      streaming={liveContinues && i === turns.length - 1 && running}
                    />
                  ),
                )}
                {showLive && !liveContinues ? (
                  <div>
                    {live.transcript.parts.length ? (
                      <Parts parts={live.transcript.parts} streaming={running} />
                    ) : running ? (
                      <Thinking />
                    ) : null}
                  </div>
                ) : null}
              </div>
            </div>
          </div>

          <div className="mx-auto w-full max-w-[760px] px-5 pb-5">
            {question && !questionClosed ? (
              <QuestionCard
                key={question.id}
                pending={question}
                onDismiss={() => setClosedQuestions((s) => new Set(s).add(question.id))}
                onResumed={(run) => {
                  if (run) setRunId(run.id);
                  void load();
                }}
              />
            ) : null}
            {question && questionClosed && !approvals.length ? (
              <div className="mb-2 flex items-center gap-2 px-1 text-[12.5px] text-muted">
                <MessageCircleQuestion className="size-3.5 shrink-0" />
                <span>Roarr AI is waiting on {question.questions.length === 1 ? "your answer" : "your answers"}. Reply below, or</span>
                <button
                  onClick={() =>
                    setClosedQuestions((s) => {
                      const next = new Set(s);
                      next.delete(question.id);
                      return next;
                    })
                  }
                  className="text-ink underline underline-offset-2 hover:text-near"
                >
                  show the {question.questions.length === 1 ? "question" : "questions"}
                </button>
              </div>
            ) : null}
          {approvals.map((a) => (
              <ApprovalCard
                key={a.id}
                approval={a}
                onResumed={(run) => {
                  if (run) setRunId(run.id);
                  void load();
                }}
              />
            ))}
            {error ? <p className="mb-2 rounded border border-danger/30 px-3 py-2 text-sm text-danger">{error}</p> : null}
            <Composer
              ref={composer}
              workspaceId={ws}
              onSend={send}
              onStop={stop}
              running={running}
              disabled={waiting}
              placeholder={
                approvals.length
                  ? "Approve or reject the action above first"
                  : question
                    ? questionClosed
                      ? "Reply to Roarr AI"
                      : "Answer the question above"
                    : "Message Roarr AI"
              }
              toolbar={<ModelPicker value={model} onChange={chooseModel} disabled={running} />}
            />
          </div>
        </div>
        {assetPanel ? (
          <div className={`panel-in hidden h-full shrink-0 pr-3 pb-3 lg:flex ${hasProgress ? "pt-14" : "pt-3"}`}>
            <AssetResize width={assetWidth} onWidth={setAssetWidth}>
              {assetPanel}
            </AssetResize>
          </div>
        ) : null}
        {assetPanel ? <div className="fixed inset-0 z-40 flex flex-col bg-ink/20 p-3 lg:hidden">{assetPanel}</div> : null}
        {planVisible ? (
          <div className={`panel-in hidden h-full shrink-0 pr-3 pb-3 lg:flex ${assets.length ? "pt-14" : "pt-3"}`}>
            <div className="flex h-full min-h-0 w-[320px] flex-col">{panel(closeProgress)}</div>
          </div>
        ) : null}
        {drawerOpen && hasProgress ? (
          <div className="fixed inset-0 z-40 flex justify-end bg-ink/20 p-3 lg:hidden">
            <button className="absolute inset-0" aria-label="Hide progress" onClick={() => setDrawerOpen(false)} />
            <div className="relative flex h-full w-[320px] max-w-full flex-col">{panel(() => setDrawerOpen(false))}</div>
          </div>
        ) : null}
        <div className="absolute top-3 right-3 z-20 flex flex-col items-end gap-2">
          {assets.length && !shownAsset ? (
            <button
              onClick={() => latestAsset && setOpenAsset({ id: latestAsset.id, version: null })}
              title="Show assets"
              className="panel-in flex items-center gap-1.5 rounded-full border border-ink bg-canvas px-3 py-1.5 text-xs text-ink hover:bg-stone"
            >
              <Layers className="size-3.5" />
              <span className="tabular-nums">
                {assets.length} {assets.length === 1 ? "asset" : "assets"}
              </span>
            </button>
          ) : null}
          {hasProgress ? (
            <button
              onClick={openProgress}
              title="Show progress"
              className={`panel-in flex items-center gap-1.5 rounded-full border border-ink bg-canvas px-3 py-1.5 text-xs text-ink hover:bg-stone ${
                planVisible ? "lg:hidden" : ""
              }`}
            >
              <ListChecks className="size-3.5" />
              <span className="tabular-nums">{progressLabel}</span>
            </button>
          ) : null}
        </div>
      </div>
    </AssetContext.Provider>
  );
}

function AssetResize({
  width,
  onWidth,
  children,
}: {
  width: number;
  onWidth: (width: number) => void;
  children: React.ReactNode;
}) {
  const drag = useRef<{ x: number; width: number } | null>(null);

  function onPointerDown(e: React.PointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    e.preventDefault();
    drag.current = { x: e.clientX, width };
    e.currentTarget.setPointerCapture(e.pointerId);
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
  }

  function onPointerMove(e: React.PointerEvent<HTMLDivElement>) {
    if (!drag.current) return;
    onWidth(clampAssetWidth(drag.current.width + (drag.current.x - e.clientX)));
  }

  function onPointerUp(e: React.PointerEvent<HTMLDivElement>) {
    if (!drag.current) return;
    drag.current = null;
    document.body.style.cursor = "";
    document.body.style.userSelect = "";
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
  }

  function onKeyDown(e: React.KeyboardEvent) {
    const step = e.shiftKey ? 40 : 16;
    if (e.key === "ArrowLeft") onWidth(clampAssetWidth(width + step));
    else if (e.key === "ArrowRight") onWidth(clampAssetWidth(width - step));
    else return;
    e.preventDefault();
  }

  const { min, max } = assetWidthBounds();

  return (
    <div className="relative flex h-full min-h-0 flex-col" style={{ width }}>
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize assets panel"
        aria-valuemin={min}
        aria-valuemax={max}
        aria-valuenow={width}
        tabIndex={0}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onKeyDown={onKeyDown}
        className="group absolute inset-y-0 -left-1.5 z-10 w-3 cursor-col-resize touch-none"
      >
        <span className="absolute top-1/2 left-1/2 h-12 w-1 -translate-x-1/2 -translate-y-1/2 rounded-full bg-line transition-colors group-hover:bg-ink/45 group-focus-visible:bg-ink/55" />
      </div>
      {children}
    </div>
  );
}

function UserMessage({ message }: { message: Message }) {
  const attached = message.parts.filter((p): p is Extract<Part, { type: "attachment" }> => p.type === "attachment");
  return (
    <div className="flex flex-col items-end gap-2">
      {attached.length ? <MessageAttachments items={attached} /> : null}
      {message.content ? (
        <div className="max-w-[85%] rounded-lg bg-stone px-4 py-3 text-[15px] leading-[1.5] whitespace-pre-wrap">
          {message.content}
        </div>
      ) : null}
    </div>
  );
}

type Turn = { kind: "user"; message: Message } | { kind: "assistant"; key: string; messages: Message[]; parts: Part[] };

/** Consecutive assistant messages (a reply that paused and resumed) become one turn. */
function buildTurns(messages: Message[]): Turn[] {
  const turns: Turn[] = [];
  for (const m of messages) {
    const last = turns[turns.length - 1];
    if (m.role === "assistant" && last?.kind === "assistant") {
      last.messages.push(m);
      last.parts = mergeParts(last.parts, m.parts);
    } else if (m.role === "assistant") {
      turns.push({ kind: "assistant", key: m.id, messages: [m], parts: m.parts });
    } else {
      turns.push({ kind: "user", message: m });
    }
  }
  return turns;
}

/** Append a continuation's parts; a tool call that was paused and then ran shows once, with its result. */
function mergeParts(earlier: Part[], later: Part[]): Part[] {
  const out = [...earlier];
  for (const p of later) {
    if (p.type === "tool" || p.type === "subagent") {
      const i = out.findIndex((q) => (q.type === "tool" || q.type === "subagent") && q.id === p.id);
      if (i >= 0) {
        out[i] = p;
        continue;
      }
    }
    out.push(p);
  }
  return out;
}

function AssistantTurn({ messages, parts, streaming }: { messages: Message[]; parts: Part[]; streaming: boolean }) {
  const { find } = useModels();
  const last = messages[messages.length - 1];
  const modelName = find(last.meta.model)?.name ?? last.meta.model;
  const status = last.meta.status;
  const usage = messages.reduce(
    (acc, m) => ({
      tokens: acc.tokens + (m.meta.usage?.input_tokens ?? 0) + (m.meta.usage?.output_tokens ?? 0),
      calls: acc.calls + (m.meta.usage?.model_calls ?? 0),
    }),
    { tokens: 0, calls: 0 },
  );
  return (
    <div className="group">
      <Parts parts={parts} streaming={streaming} />
      {!streaming ? (
        <div className="mt-1 flex gap-3 text-xs text-faint opacity-0 transition-opacity group-hover:opacity-100">
          {modelName ? <span>{modelName}</span> : null}
          {status && status !== "completed" && status !== "interrupted" ? <span className="capitalize">{status}</span> : null}
          {usage.calls ? (
            <span>
              {usage.tokens.toLocaleString()} tokens across {usage.calls} model {usage.calls === 1 ? "call" : "calls"}
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function Thinking() {
  return (
    <div className="flex items-center gap-1.5 py-2" aria-label="Roarr AI is working">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="size-1.5 animate-pulse rounded-full bg-faint"
          style={{ animationDelay: `${i * 150}ms` }}
        />
      ))}
    </div>
  );
}
