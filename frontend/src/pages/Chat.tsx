import { ArrowRight, Check, Copy, ImageIcon, Layers, ListChecks, Megaphone, MessageCircleQuestion, Plug, Store, TrendingUp, type LucideIcon } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useOutletContext } from "react-router-dom";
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
import { Mark } from "../components/ui";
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
import { stripHighlights } from "../lib/highlight";
import { useAccess, useAuth, useWorkspaceId } from "../lib/auth";
import { BRAND } from "../lib/brand";
import { rememberPreSettingsPath } from "../lib/settings-nav";
import { AUTO_MODEL, pickModel, useModels } from "../lib/models";
import { hasUsage, sessionUsage } from "../lib/session";
import { useRunStream } from "../lib/useRunStream";

const ASSET_MIN = 280;
const ASSET_MAX = 640;
const ASSET_DEFAULT = 380;
const ASSET_WIDTH_KEY = "roarr.assetPanelWidth";

/** Keep a usable chat column: sidebar plus a minimum chat width. */
function assetWidthBounds() {
  const room = window.innerWidth - 272 - 440;
  return { min: ASSET_MIN, max: Math.max(ASSET_MIN, Math.min(ASSET_MAX, room)) };
}

function clampAssetWidth(width: number) {
  const { min, max } = assetWidthBounds();
  return Math.round(Math.min(max, Math.max(min, width)));
}

/** The id of a message shown before the server has it. */
const OUTGOING_ID = "outgoing";

/** What a new chat was created for, handed to its page so it shows (and streams) before it loads. */
type Sent = { message: Message; run: Run; title: string };

/** The merchant's message as it will look once saved, to show it the moment it's sent. */
function outgoingMessage(text: string, attachments: Attachment[]): Message {
  return {
    id: OUTGOING_ID,
    role: "user",
    content: text,
    parts: [
      ...(text ? [{ type: "text" as const, text }] : []),
      ...attachments.map((a) => ({ type: "attachment" as const, ...a })),
    ],
    meta: {},
    run_id: null,
    created_at: new Date().toISOString(),
  };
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
  const location = useLocation();
  const { refreshConversations, refreshUsage, workspaceUsage } = useOutletContext<ShellContext>();
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [assetWidth, setAssetWidth] = useState(readAssetWidth);
  // A chat created from the start screen arrives with its first message and run.
  const [seed] = useState(() => {
    const sent = (location.state as { sent?: Sent } | null)?.sent;
    return sent && sent.run.conversation_id === conversationId ? sent : null;
  });
  const [runId, setRunId] = useState<string | null>(seed?.run.id ?? null);
  // The message just sent, shown until the chat's messages include it.
  const [outgoing, setOutgoing] = useState<Message | null>(seed?.message ?? null);
  const stopRequested = useRef(false);
  const [error, setError] = useState("");
  const [notFound, setNotFound] = useState(false);
  const { me } = useAuth();
  const access = useAccess();
  const canChat = access.can("chat", "write");
  const canApprove = access.can("approvals", "write");
  const firstName = me?.user.name.trim().split(/\s+/)[0] ?? "";
  const models = useModels();
  const [chosenModel, setChosenModel] = useState<string | null>(null);
  // Auto by default; a concrete pick (here or remembered) locks that model for chat.
  const model = pickModel(models, chosenModel, detail?.model, models.remembered());
  const resolvedModel = model === AUTO_MODEL ? (models.autoResolved() ?? model) : model;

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

  // The hand-off is read once: a reload of this page loads the chat as usual.
  useEffect(() => {
    if (seed) navigate(location.pathname, { replace: true, state: null });
  }, [seed, navigate, location.pathname]);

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
  // Text of a message that failed to send. The box moves between the start screen and the chat
  // (a new instance), so it's put back after that render, into the box that's showing.
  const [unsent, setUnsent] = useState<string | null>(null);
  useEffect(() => {
    if (unsent === null) return;
    composer.current?.setText(unsent);
    setUnsent(null);
  }, [unsent]);

  async function send(text: string, attachments: Attachment[] = []) {
    setError("");
    stopRequested.current = false;
    // Show the message and the thinking indicator now; the requests below take a few round trips.
    setOutgoing(outgoingMessage(text, attachments));
    try {
      let id = conversationId;
      if (!id)
        id = (await api<ConversationSummary>(`/workspaces/${ws}/conversations`, { method: "POST", json: {} })).id;
      const res = await api<{ message: Message; run: Run; conversation: ConversationSummary }>(
        `/workspaces/${ws}/conversations/${id}/messages`,
        { method: "POST", json: { content: text, model, attachments: attachments.map((a) => a.file_id) } },
      );
      // Stop was pressed before the run existed.
      if (stopRequested.current) void api(`/runs/${res.run.id}/cancel`, { method: "POST" }).catch(() => undefined);
      refreshConversations();
      if (!conversationId) {
        const sent: Sent = { message: res.message, run: res.run, title: res.conversation.title };
        navigate(`/chat/${id}`, { state: { sent } });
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
      setOutgoing(null);
      setRunId(res.run.id);
    } catch (e) {
      // Take the message back out and return its text to the box, so it can be sent again.
      setOutgoing(null);
      if (text) setUnsent(text);
      setError(e instanceof Error ? e.message : "Couldn't send the message");
    }
  }

  const sending = outgoing?.id === OUTGOING_ID;

  async function stop() {
    if (sending) stopRequested.current = true;
    else if (runId) await api(`/runs/${runId}/cancel`, { method: "POST" }).catch(() => undefined);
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
  const modelWindow = models.find(resolvedModel)?.context_window ?? null;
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
    return (
      <div className="grid flex-1 place-items-center px-6 text-center">
        <div>
          <p className="font-display text-[20px] font-semibold tracking-[-0.01em]">Chat not found</p>
          <p className="mt-1.5 text-sm text-muted">This chat doesn't exist or was deleted.</p>
          <Link to="/chat" className="mt-5 inline-flex h-9 items-center rounded-[10px] bg-near px-4 text-[13px] font-medium text-white hover:bg-near-hover">
            Start a new chat
          </Link>
        </div>
      </div>
    );
  }

  const messages = detail?.messages ?? [];
  const pendingMessage = outgoing && !messages.some((m) => m.id === outgoing.id) ? outgoing : null;
  const busy = running || sending;
  const title =
    detail?.title ?? seed?.title ?? (pendingMessage ? pendingMessage.content.split("\n")[0].slice(0, 80) || "New chat" : null);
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
      running={running}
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
  const turns = buildTurns(pendingMessage ? [...messages, pendingMessage] : messages);
  const showLive = !!live && !(live.finished && messages.some((m) => m.run_id === runId && m.role === "assistant"));
  const liveContinues = showLive && turns[turns.length - 1]?.kind === "assistant";
  const approvals = running ? [] : (detail?.pending_approvals ?? []);
  const questions = running ? [] : (detail?.pending_questions ?? []);
  const question = questions[0];
  const questionClosed = !!question && closedQuestions.has(question.id);
  const waiting = approvals.length > 0 || (!!question && !questionClosed);
  const empty = !pendingMessage && (!conversationId || (detail && messages.length === 0 && !running));

  const isDesktop = () => window.matchMedia("(min-width: 1024px)").matches;
  function toggleProgress() {
    if (planVisible && isDesktop()) closeProgress();
    else openProgress();
  }
  function toggleAssets() {
    if (shownAsset) setOpenAsset(null);
    else if (latestAsset) setOpenAsset({ id: latestAsset.id, version: null });
  }
  const notConnected = connectors.filter((c) => c.status !== "connected");
  const modelName = model === AUTO_MODEL ? models.labelFor(AUTO_MODEL) : models.find(model)?.name;

  // Everything docked with the message box: a waiting question or approval, errors, then the composer.
  const dock = (
    <>
      {question && !questionClosed && canChat ? (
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
      {question && questionClosed && canChat && !approvals.length ? (
        <div className="mb-2 flex items-center gap-2 px-1 text-[12.5px] text-muted">
          <MessageCircleQuestion className="size-3.5 shrink-0 text-link" />
          <span>
            {BRAND} is waiting on {question.questions.length === 1 ? "your answer" : "your answers"}. Reply below, or
          </span>
          <button
            onClick={() =>
              setClosedQuestions((s) => {
                const next = new Set(s);
                next.delete(question.id);
                return next;
              })
            }
            className="font-medium text-link underline-offset-2 hover:underline"
          >
            show the {question.questions.length === 1 ? "question" : "questions"}
          </button>
        </div>
      ) : null}
      {approvals.map((a) => (
        <ApprovalCard
          key={a.id}
          approval={a}
          canDecide={canApprove}
          onResumed={(run) => {
            if (run) setRunId(run.id);
            void load();
          }}
        />
      ))}
      {error ? <p className="mb-2 rounded-[10px] border border-danger/25 bg-danger-soft px-3.5 py-2.5 text-sm text-danger">{error}</p> : null}
      <Composer
        ref={composer}
        workspaceId={ws}
        onSend={send}
        onStop={stop}
        running={busy}
        disabled={waiting || !canChat}
        placeholder={
          !canChat
            ? "You have view-only access to chats"
            : approvals.length
            ? "Approve or reject the action above first"
            : question
              ? questionClosed
                ? `Reply to ${BRAND}`
                : "Answer the question above"
              : empty
                ? "Ask anything about your store, ads or growth"
                : `Message ${BRAND}`
        }
        toolbar={<ModelPicker value={model} onChange={chooseModel} disabled={busy} />}
      />
    </>
  );

  return (
    <AssetContext.Provider value={assetCtx}>
      <div className="flex min-h-0 flex-1 flex-col">
        {conversationId || pendingMessage ? (
          <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-canvas px-4 sm:px-5">
            <div className="min-w-0 flex-1">
              <h1 className="truncate text-[14px] leading-tight font-semibold tracking-[-0.01em]">{title ?? " "}</h1>
              <p className="mt-0.5 flex items-center gap-1.5 truncate text-[12px] leading-tight text-faint">
                {busy ? (
                  <>
                    <span className="size-1.5 shrink-0 animate-pulse rounded-full bg-accent" />
                    Working
                  </>
                ) : waiting ? (
                  <>
                    <span className="size-1.5 shrink-0 rounded-full bg-warn" />
                    Waiting for you
                  </>
                ) : (
                  (modelName ?? " ")
                )}
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              {stats ? <UsagePill chat={stats} workspace={workspaceUsage} /> : null}
              {assets.length ? (
                <HeaderButton
                  icon={Layers}
                  label="Assets"
                  badge={String(assets.length)}
                  active={!!shownAsset}
                  title={shownAsset ? "Hide assets" : "Show assets"}
                  onClick={toggleAssets}
                />
              ) : null}
              {hasProgress ? (
                <HeaderButton
                  icon={ListChecks}
                  label="Activity"
                  badge={todos?.length ? progressLabel : undefined}
                  active={planVisible}
                  title={planVisible ? "Hide activity" : "Show activity"}
                  onClick={toggleProgress}
                />
              ) : null}
            </div>
          </header>
        ) : null}

        <div className="relative flex min-h-0 flex-1">
          <div
            className="relative flex min-w-0 flex-1 flex-col"
            onDragOver={(e) => {
              if (waiting || !canChat || !e.dataTransfer.types.includes("Files")) return;
              e.preventDefault();
              setDropping(true);
            }}
            onDragLeave={(e) => {
              if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDropping(false);
            }}
            onDrop={(e) => {
              setDropping(false);
              if (waiting || !canChat || !e.dataTransfer.files.length) return;
              e.preventDefault();
              composer.current?.addFiles(e.dataTransfer.files);
            }}
          >
            {dropping ? (
              <div className="pointer-events-none absolute inset-3 z-30 grid place-items-center rounded-2xl border-2 border-dashed border-agent bg-wash/85 text-[15px] font-medium text-link">
                Drop images or videos to attach them
              </div>
            ) : null}

            {empty ? (
              <div className="min-h-0 flex-1 overflow-y-auto">
                <div className="rise-in mx-auto flex min-h-full w-full max-w-[720px] flex-col justify-center px-5 py-10">
                  <Mark className="size-12" />
                  <h1 className="mt-6 font-display text-[32px] leading-[1.1] font-semibold tracking-[-0.03em] text-near sm:text-[40px]">
                    What should we work on{firstName ? `, ${firstName}` : ""}?
                  </h1>
                  <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-muted">
                    {BRAND} reads your connected store and ad account, researches the web, plans multi-step work with helper
                    agents, and asks before changing anything.
                  </p>
                  <div className="mt-7">{dock}</div>
                  <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
                    {STARTERS.map((st) => (
                      <button
                        key={st.title}
                        type="button"
                        disabled={waiting || !canChat}
                        onClick={() => composer.current?.setText(st.prompt)}
                        className="group flex items-start gap-3 rounded-xl border border-line bg-canvas p-3.5 text-left shadow-card transition-colors hover:border-agent/60 hover:bg-wash/50 disabled:opacity-50"
                      >
                        <span className="grid size-9 shrink-0 place-items-center rounded-[10px] bg-wash text-link transition-colors group-hover:bg-canvas">
                          <st.icon className="size-[18px]" />
                        </span>
                        <span className="min-w-0">
                          <span className="block text-[13.5px] font-semibold tracking-[-0.01em]">{st.title}</span>
                          <span className="mt-0.5 block text-[12.5px] leading-snug text-muted">{st.prompt}</span>
                        </span>
                      </button>
                    ))}
                  </div>
                  {notConnected.length && access.can("integrations", "write") ? (
                    <Link
                      to="/settings/connectors"
                      onClick={() => rememberPreSettingsPath("/chat")}
                      className="group mt-4 flex items-center gap-2.5 rounded-xl border border-warn/30 bg-warn-soft px-3.5 py-2.5 text-[13px] text-ink"
                    >
                      <Plug className="size-4 shrink-0 text-warn" />
                      <span className="min-w-0 flex-1">
                        {notConnected.every((c) => c.status === "needs_reconnect") ? "Reconnect" : "Connect"}{" "}
                        {notConnected.map((c) => c.name).join(" and ")} so answers use your real data.
                      </span>
                      <span className="flex shrink-0 items-center gap-1 font-medium">
                        Integrations <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" />
                      </span>
                    </Link>
                  ) : null}
                </div>
              </div>
            ) : (
              <>
                <div
                  ref={scroller}
                  className="min-h-0 flex-1 overflow-y-auto"
                  onScroll={(e) => {
                    const el = e.currentTarget;
                    pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
                  }}
                >
                  <div className="mx-auto max-w-[800px] space-y-8 px-5 pt-7 pb-6">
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
                    {showLive && !liveContinues && (live.transcript.parts.length || running) ? (
                      <AssistantFrame>
                        {live.transcript.parts.length ? <Parts parts={live.transcript.parts} streaming={running} /> : <Thinking />}
                      </AssistantFrame>
                    ) : sending || (pendingMessage && !live) ? (
                      // Sent, and the run's stream isn't open yet.
                      <AssistantFrame>
                        <Thinking />
                      </AssistantFrame>
                    ) : null}
                  </div>
                </div>

                <div className="mx-auto w-full max-w-[800px] px-5 pb-3">
                  {dock}
                  <p className="mt-2 hidden text-center text-[11.5px] text-faint sm:block">
                    {BRAND} asks before it changes anything in your store or ad account.
                  </p>
                </div>
              </>
            )}
          </div>

          {assetPanel ? (
            <div className="panel-in hidden h-full shrink-0 py-3 pr-3 lg:flex">
              <AssetResize width={assetWidth} onWidth={setAssetWidth}>
                {assetPanel}
              </AssetResize>
            </div>
          ) : null}
          {assetPanel ? <div className="fixed inset-0 z-40 flex flex-col bg-near/40 p-3 lg:hidden">{assetPanel}</div> : null}
          {planVisible ? (
            <div className="panel-in hidden h-full shrink-0 py-3 pr-3 lg:flex">
              <div className="flex h-full min-h-0 w-[320px] flex-col">{panel(closeProgress)}</div>
            </div>
          ) : null}
          {drawerOpen && hasProgress ? (
            <div className="fixed inset-0 z-40 flex justify-end bg-near/40 p-3 lg:hidden">
              <button className="absolute inset-0" aria-label="Hide activity" onClick={() => setDrawerOpen(false)} />
              <div className="relative flex h-full w-[320px] max-w-full flex-col">{panel(() => setDrawerOpen(false))}</div>
            </div>
          ) : null}
        </div>
      </div>
    </AssetContext.Provider>
  );
}

const STARTERS: { icon: LucideIcon; title: string; prompt: string }[] = [
  { icon: Store, title: "Audit my store", prompt: "Audit my store and tell me the three biggest growth opportunities." },
  { icon: Megaphone, title: "Review my Meta ads", prompt: "Review the last 30 days of my Meta ads and tell me what to scale, fix or pause." },
  { icon: TrendingUp, title: "Build a growth plan", prompt: "Build a 90-day growth plan for my store." },
  { icon: ImageIcon, title: "Create ad creatives", prompt: "Create three ad creative concepts for my best-selling product." },
];

/** A toggle in the chat header: icon, label, an optional count, lit while its panel is open. */
function HeaderButton({
  icon: Icon,
  label,
  badge,
  active,
  title,
  onClick,
}: {
  icon: LucideIcon;
  label: string;
  badge?: string;
  active: boolean;
  title: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      aria-label={title}
      aria-pressed={active}
      className={`flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[12.5px] font-medium transition-colors ${
        active ? "border-agent/50 bg-wash text-link" : "border-line bg-canvas text-ink hover:bg-hover"
      }`}
    >
      <Icon className="size-3.5" />
      <span className="hidden sm:inline">{label}</span>
      {badge ? (
        <span className={`rounded-md px-1.5 text-[11px] leading-[18px] tabular-nums ${active ? "bg-canvas text-link" : "bg-stone text-muted"}`}>
          {badge}
        </span>
      ) : null}
    </button>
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
        <span className="absolute top-1/2 left-1/2 h-12 w-1 -translate-x-1/2 -translate-y-1/2 rounded-full bg-line transition-colors group-hover:bg-agent group-focus-visible:bg-agent" />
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
        <div className="max-w-[85%] rounded-2xl rounded-br-md border border-agent/15 bg-wash px-4 py-2.5 text-[15px] leading-[1.55] whitespace-pre-wrap text-ink">
          {message.content}
        </div>
      ) : null}
    </div>
  );
}

/** A reply: the brand mark and name, then whatever the agent did and said. */
function AssistantFrame({ children }: { children: React.ReactNode }) {
  return (
    <div className="group/turn sm:flex sm:gap-3">
      <Mark className="hidden size-7 sm:block" />
      <div className="min-w-0 flex-1">
        <p className="mb-1 flex items-center gap-2 text-[13px] leading-7 font-semibold text-near">
          <Mark className="size-5 sm:hidden" />
          {BRAND}
        </p>
        {children}
      </div>
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={() => {
        void navigator.clipboard.writeText(text).then(() => {
          setCopied(true);
          window.setTimeout(() => setCopied(false), 1500);
        });
      }}
      className="-ml-1.5 flex h-7 items-center gap-1.5 rounded-md px-1.5 text-[12px] text-muted hover:bg-hover hover:text-ink"
    >
      {copied ? <Check className="size-3.5 text-success" /> : <Copy className="size-3.5" />}
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

/** The reply's answer: the text after the agent's last step. */
function answerOf(parts: Part[]): string {
  const out: string[] = [];
  for (let i = parts.length - 1; i >= 0; i--) {
    const p = parts[i];
    if (p.type === "text") out.unshift(p.text);
    else if (p.type !== "asset" && p.type !== "error") break;
  }
  return out.join("\n\n");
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
  const answer = streaming ? "" : answerOf(parts);
  // Model and token details stay out of the way until the reply is hovered or focused.
  const quiet = "opacity-0 transition-opacity group-hover/turn:opacity-100 group-focus-within/turn:opacity-100";
  return (
    <AssistantFrame>
      <Parts parts={parts} streaming={streaming} />
      {!streaming ? (
        <div className="mt-2 flex min-h-7 flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-faint">
          {answer ? <CopyButton text={stripHighlights(answer)} /> : null}
          {modelName ? <span className={quiet}>{modelName}</span> : null}
          {status === "cancelled" || status === "failed" ? (
            <span className="rounded-md bg-warn-soft px-2 py-0.5 font-medium text-warn">
              {status === "cancelled" ? "Stopped before finishing" : "Failed before finishing"}. Send a message to continue.
            </span>
          ) : null}
          {usage.calls ? (
            <span className={`tabular-nums ${quiet}`}>
              {usage.tokens.toLocaleString()} tokens · {usage.calls} model {usage.calls === 1 ? "call" : "calls"}
            </span>
          ) : null}
        </div>
      ) : null}
    </AssistantFrame>
  );
}

function Thinking() {
  return (
    <div className="flex h-7 items-center gap-2 text-sm" aria-label={`${BRAND} is working`}>
      <span className="flex items-center gap-1">
        {[0, 1, 2].map((i) => (
          <span key={i} className="size-1.5 animate-pulse rounded-full bg-agent" style={{ animationDelay: `${i * 150}ms` }} />
        ))}
      </span>
      <span className="shimmer">Thinking…</span>
    </div>
  );
}
