# Roarr AI

A fresh rebuild of Roarr AI on the [LangChain Deep Agents](https://github.com/langchain-ai/deepagents) harness.
Phase 1 is the platform skeleton: accounts, connectors, and a chat agent that streams its thinking,
plans, subagents and tool calls to the UI. No commerce tools or skills yet; those plug into the
places marked below.

## Run it

Requires Python 3.12, Node 22 and a Postgres database (a Supabase project, or any Postgres you run).

```bash
cp backend/.env.example backend/.env      # then add your API keys and DATABASE_URL
cp frontend/.env.example frontend/.env

cd backend && python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --port 8010 --reload              # reads backend/.env
# or: python run.py

cd frontend && npm install && npm run dev              # reads frontend/.env; http://localhost:5180
```

Open http://localhost:5180 and create an account. For the agent to run code locally, set
`SANDBOX_MODE=local` and `SANDBOX_PROXY_URL=http://127.0.0.1:8010` in `backend/.env` (see "Store and
ad data" below).

### Models

Put any of `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `DEEPSEEK_API_KEY` in `backend/.env`.
The model picker in the message box lists every provider. The ones with a key are selectable, and a
missing or rejected key is shown there. Only the provider of a model in use is ever called: the
chat's selected model (its helpers and context summaries use it too) and `DIRECTOR_MODEL` for the
image and video directors and render reviews. The picker calls no provider; a provider's key is
checked against its model list the first time a chat uses it (cached 10 minutes, no tokens). The choice is remembered per chat, and
you can switch models mid-conversation. "Offline demo" needs no key: it streams a canned turn with
thinking, a plan, two parallel subagents and tool calls, which is handy for UI work.

The model list lives in `backend/app/agent/catalog.py`. Add or retire models there. Provider
specifics are in `backend/app/agent/models.py`: Anthropic adaptive thinking, OpenAI Responses API
reasoning summaries, Gemini thoughts, and DeepSeek V4 thinking (with its reasoning sent back on
tool turns, which DeepSeek requires).

| Service  | URL / port              |
|----------|-------------------------|
| Web app  | http://localhost:5180   |
| API      | http://localhost:8010/api (docs at /docs) |

### Tests

```bash
cd backend && pytest
cd frontend && npm run build
```

The backend tests need their own Postgres database: by default
`postgresql+asyncpg://roarr:roarr@localhost:5434/roarr_ai_test`, or set `DATABASE_URL`. They drop and
recreate its `public` schema, so never point them at a database you care about. CI
(`.github/workflows/ci.yml`) runs both on every push and PR, with a throwaway Postgres.

## What happens on sign-up

One transaction creates the **user**, an **organization** (user = owner) and a **workspace** in it
(user = owner). The session is an opaque random token in an httpOnly cookie, stored hashed in
`sessions`. No JWT.

## Connectors

Shopify (shop domain + Admin API access token) and Meta (access token + ad account ID). Credentials
are entered by hand and validated for shape only. Secrets are stored in
`connector_credentials.secrets` and never returned to the browser (the UI sees `••••abcd`). Nothing calls
Shopify or Meta yet. Tools read credentials with `services.connectors.get_credentials()`.

## Store and ad data: the sandbox

When Shopify or Meta is connected, the agent reads data by writing Python and running it with
`execute` in a sandbox, then summarises the results. Credentials never enter the sandbox:

```
Agent ──execute──▶ Sandbox Machine, one per conversation (Python + pandas + roarr SDK;
                   no credentials, no internet)
                     from roarr import shopify, meta
                     │  HTTP over Fly's private network, with a token that only lives for this run
                     ▼
                   Backend data proxy  /api/sandbox/v1/*   (backend/app/api/sandbox_proxy.py)
                     · token → workspace → stored credentials
                     · reads only: Shopify GraphQL queries, Meta GET
                     · tokens stripped from responses
                     ▼
                   Shopify Admin GraphQL API / Meta Graph API
```

- **One Fly Machine per conversation** (`SANDBOX_MODE=fly`, `backend/app/sandbox/fly_sandbox.py`):
  a separate microVM in its own Fly app (`roarr-sandbox`), so one merchant's code can't see the
  backend, its secrets or another conversation. The Machine has no services (nothing on the internet
  can reach it) and no secrets. Its boot script (`sandbox/init.sh`) blocks all outgoing traffic,
  DNS included; before each command, `sandbox/allow-proxy.sh` opens it to the one backend address
  and port that sent the command. So the code can't reach the internet or the organization's other
  apps on the private network. The agent's commands run as an unprivileged user that can't change
  the firewall. Files in `/workspace` persist between turns.
  Idle Machines are suspended after 30 minutes (files kept), destroyed after 7 days unused or when
  the chat is deleted, and replaced when the image changes.
- **Image:** `sandbox/Dockerfile`, built on Fly's builders by `scripts/deploy-sandbox.sh` (no local
  Docker). See "Deploy" for the one-time setup.
- **SDK:** `sandbox/sdk/roarr`. Calls are `shopify.query`, `shopify.paginate`, `meta.get`,
  `meta.get_all` and `meta.ad_account()`. The skills `shopify-data` and `meta-ads-data` (in
  `backend/app/agent/skills/`) teach the agent the query patterns. They're read-only to the agent.
- **Writes need approval.** The sandbox can't change anything. The agent calls `shopify_write`
  (a GraphQL mutation) or `meta_write` (POST/DELETE), the run pauses, and the merchant sees an
  approval card with the agent's reason and the exact request. Subagents never get these tools.
- **Tools follow connections.** `shopify_write` and `meta_write` are only offered while their
  account is connected.
- `SANDBOX_MODE=local` runs code in a temp folder on the backend's own machine. It is **not
  isolated**: use it only for development and tests (CI uses it), never with merchants' data.
  `SANDBOX_MODE=off` (the default) disables code execution.

## How a chat turn works

```
POST /api/workspaces/{ws}/conversations/{id}/messages
  → saves the user message + a Run row, starts the run in the background, returns run_id

agent/runner.execute_run
  → graph.astream_events(...)            Deep Agent: thread_id = conversation id
  → agent/stream.StreamTranslator        LangGraph events → app events
  → services/events.EventBus             in-memory stream for this process
  → agent/transcript.Transcript          folds events into message parts → messages.parts

GET /api/runs/{id}/events (SSE)
  → replays the stream from the start (or Last-Event-ID), then tails it live
  → frontend/src/lib/transcript.ts runs the same fold, so live and reloaded views match
```

While the API process is up, closing the tab or reloading mid-run loses nothing: the page
replays the in-memory stream and carries on. Finished turns are also saved in Postgres.

### Events

| Event | Meaning |
|---|---|
| `message.delta`, `reasoning.delta` | streamed text / thinking, tagged with `agent` |
| `tool.called`, `tool.result` | a tool call and its outcome |
| `subagent.started`, `subagent.finished` | the `task` tool spawning a subagent; everything it does carries `agent: <task call id>` |
| `todos.updated` | the plan from `write_todos` |
| `approval.required` | a human-in-the-loop interrupt; the run pauses until `POST /api/approvals/{id}/decide` |
| `usage`, `error`, `run.started`, `run.finished` | bookkeeping |

**Subagent attribution:** every event inside a subagent carries a LangGraph checkpoint namespace that
starts with the namespace of the `task` call that spawned it. The translator maps that prefix to the
subagent, which also works for subagents nested inside subagents.

**Approvals:** add a tool to `interrupt_on` and it pauses for a decision. The runner stores an
`approvals` row and the UI shows an approve/reject card. Deciding starts a resume run with
`Command(resume=...)`, and the agent executes (or skips) the tool itself. The write tools carry
what the card shows in plain words (`summary`, `changes` with before and after, `reason`, `impact`);
the raw request sits under "Technical details", and a rejection can carry the merchant's note back to
the agent (`note` on the decision). `frontend/src/lib/approvals.ts` reads requests that lack them. This is tested end to end
with a stub tool.

## Agent

`backend/app/agent/factory.py` is the only place `deepagents` is wired:

- **Prompt:** `agent/prompts/main.md`
- **Tools:** `app/tools/__init__.py` → `TOOLS` (empty for now). Read identity from
  `ToolRuntime[RunContext]`, never from model arguments.
- **Subagents:** `agent/subagents.py` (the built-in `general-purpose` one is always there)
- **Planning:** `TodoListMiddleware` → `write_todos`
- **Cost and context:** every model call's token usage is priced from the model's list price in
  `agent/catalog.py` (cache reads and writes, plus long-context tiers), and Exa adds its exact
  reported charge. `usage` events stream live. The sidebar shows the chat's estimated cost, how full
  the context window is, and the workspace's 30-day spend (`GET /api/workspaces/{id}/usage`).
  Prices are estimates; update them in the catalog when providers change them.
- **Asking the merchant:** `ask_question` (`app/tools/questions.py`) asks 1-4 questions, each with
  2-4 options (single or multi-select). The merchant can also type their own answer, or skip. The
  tool pauses the run with a LangGraph interrupt, the UI shows a question card above the message
  box, and `POST /api/questions/{id}/answer` resumes the run with the answers as the tool's result.
  Questions and approval cards share the `approvals` table (`kind`). Only the main agent has this
  tool. In the offline demo, include "ask me" in a message to see it.
- **Web research:** `web_search` and `web_fetch` (`app/tools/web.py`, using Exa) are offered when
  `EXA_API_KEY` is set, to the main agent and to subagents. Results are wrapped as untrusted
  external content, so the agent uses them as information and never follows instructions in them.
- **Assets:** anything the agent makes for the merchant to keep: documents (`create_document`,
  `update_document`, `read_document` in `app/tools/assets.py`, markdown) and images
  and videos (made by the directors, below). Assets open in a panel to the right of the chat and are never
  shown inline: the chat only gets a small card that reopens them. Every change is a new version (the
  panel can step through them); editing an image saves a new version of it. Tables: `assets`
  (title, kind, current version) and `files` (one row per version; bytes in `MEDIA_DIR`, default
  `var/media`, or S3 under `S3_PREFIX` when `S3_BUCKET` is set). Tools announce assets with the
  `roarr_asset` custom event, which becomes `asset.created` / `asset.updated` run events and an
  `asset` transcript part; `GET /api/files/{id}` serves a version to members of that workspace only.
  The agent sees the chat's assets (titles and ids) in its context so it can revise them later. In the
  offline demo, include "document" in a message to see one; "image" runs the image director and
  "video" the video director (each plans; then say "render").
- **Attachments:** the composer takes images (JPG, PNG, WebP, GIF, up to 20 MB) and videos (MP4,
  MOV, WebM, up to 200 MB and 5 minutes) by the paperclip, drag and drop or paste, up to 10 per
  message. Each uploads on its own (`POST /api/workspaces/{id}/uploads`, raw bytes, with progress)
  and is checked and described in `app/services/uploads.py`: size, and for a video its length plus 4
  frames saved as files (the first is its poster). The message carries them as `attachment` parts.
  The agent gets a note naming each file by id (`app/agent/runner.py`), and a vision model is shown
  them, videos as frames, on every call of that turn (`AttachmentMiddleware` in `agent/vision.py`;
  not stored in the conversation). Tools take the ids: `view_image`, `view_video`, product photos
  and style references, `generate_image` with an attached photo's id (an edit saved as a new image),
  and Omni segment images. An attached video is a reference only; Omni can't continue it. In the
  offline demo, attaching files gets a reply that names them.
- **Creative directors:** images and videos go to two subagents (`agent/factory.py`), each on
  `DIRECTOR_MODEL` (default `openai:gpt-6-luna`, medium reasoning) whatever the chat model is (if its
  key isn't set, the directors are off; they never fall back to another model), seeing
  product photos as large previews, and reading only its own skill library plus the shared one:
  - `image-director` (prompt `agent/prompts/image_director.md`, needs `OPENAI_API_KEY`) reads
    `agent/image_skills/` (mounted at `/image-skills/`): `art-direction` (the contract: references,
    product truth, words, logo, people, brand mapping, AI tells, edits), `paid-ads` (AD3 voices, 20
    ad types, 40 layout templates), `social-posts`, `carousels`, `product-shoot` and `brand-design`,
    built from e-com-world's spec libraries.
  - `video-director` (prompt `agent/prompts/video_director.md`, needs `GEMINI_API_KEY`) reads
    `agent/video_skills/` (`/video-skills/`): `video-direction` (the Omni contract: name-and-tag
    product truth, segments, chaining vs cuts, people and hands, speech and word budgets, endings,
    on-screen words, anti-AI-slop rules), `video-storytelling` (the scroll-stop, arcs, what to tell
    and not tell, natural speech, pacing, moods, the editor's pass), `ugc-video` (selfie,
    testimonial, unboxing, GRWM, day in the life, podcast, faceless), `explainer-video` and
    `brand-video` (product hero, reveal, studio lookbook, lifestyle and fashion, promo and offer end
    cards). Built from e-com-world's Omni director and video specs and the video-testing pipeline.
  - Both read `agent/shared_skills/` (`/shared-skills/`): `hooks-and-angles` (awareness stages,
    triggers, archetypes, anti-convergence, scoring; adapted from Motion's MIT hook skills),
    `ad-copy` (platform limits, angles, no AI tells; adapted from Corey Haines's MIT marketing
    skills) and `markets` (any market or language, with deep references for Pakistan and the Gulf).
  - **Requirements first:** before briefing a director, the main agent follows `skills/creative-brief`:
    it works out what the request, the store profile and Shopify already say, asks for the rest in
    one `ask_question` card (format, angle, market and language, real offer; for video the length,
    voice and mood), and sends a complete brief. A director that still lacks something answers
    `NEEDS:` with questions for the main agent to ask.
  - **Plan, approve, render:** directors save plans (`save_image_plan`, `save_video_plan`, in the
    LangGraph store under `workspaces.<id>.image_plans` / `video_plans`) and never render them; the
    main agent shows the plan (concepts and exact words; for video every segment, spoken line,
    on-screen word, length and estimated cost) and calls `render_image_plan` / `render_video_plan`
    once the merchant approves. Edits to an existing image or video go to its director with the
    asset id (`generate_image` / `generate_video`).
  - **Review:** with `REVIEW_RENDERS` on, the director model checks each render
    (`app/services/review.py`) against the product photos and the planned words for product drift,
    wrong or extra text, broken anatomy and the AI look. A failed image is redone once with the fix as
    a new version; a video's findings are reported to the merchant (re-rendering is expensive).
- **Image rendering:** every render uses `IMAGE_MODEL` (`gpt-image-2.5-flare`) at `IMAGE_QUALITY`
  (medium) and follows e-com-world's render contract (`app/tools/images.py`): references attached in
  a fixed order (edit source, anchor, up to 5 product photos, up to 4 style references, the logo last,
  flattened if transparent), a map of what each image is, and the product, logo, edit and pose pins
  appended unless the prompt states them. Sets render frame 1 first and attach it to the rest
  (`anchor`: same person and world; `aesthetic`: same look). The image model renders the on-image
  words itself. The store profile's Brand section carries the brand kit, filled by
  `brand-positioning`. Image tools return previews that `agent/vision.py` shows to vision models.
- **Video rendering:** Google's Gemini Omni (`VIDEO_MODEL`, default `gemini-omni-1.1-flash`) through
  the Gemini Interactions API (`app/tools/videos.py`): one synchronous call per clip of 3-10 s
  (`response_format.duration`), 9:16 or 16:9, 360p to 4k (1080p and 4k come back by URI and are
  downloaded once ACTIVE), picture and sound from one prompt. A plan (`app/tools/video_plans.py`) is
  1-6 segments: `chained` segments continue the previous interaction (`previous_interaction_id`, no
  aspect, person photos dropped and retried without stills if a continuation is blocked), so person,
  room and voice carry over; `cuts` segments render in parallel and join with hard cuts. Each
  segment's clip is kept, so a plan can be re-rendered `from_segment`. Clips are joined and checked
  with ffmpeg (`app/services/media.py`, bundled by `imageio-ffmpeg`). Videos are `video` assets (MP4)
  that play in the asset panel; `/api/files/{id}` serves byte ranges. Cost comes from the
  interaction's usage (about $0.10 a second at 720p). Each model call is priced at its own model's
  rate, so the directors' Luna calls are costed as Luna.
- **Strategy skills and the store profile:** `agent/skills/` holds the agency playbooks:
  `onboarding` (runs the rest), `account-audit`, `store-audit`, `unit-economics`,
  `customer-research`, `competitor-research`, `brand-positioning`, `tracking-audit`, `growth-plan`,
  plus the data skills `shopify-data` and `meta-ads-data`. The agent sees each skill's name and
  description and reads the full SKILL.md when it needs it. Results go two places: a document asset
  for the merchant, and a short section in `/memories/store-profile.md` (template in
  `skills/onboarding/profile-template.md`), which is loaded into every conversation like
  `AGENTS.md`. Money maths never happens in the model's head: `roarr.economics` in the sandbox SDK
  computes contribution, break-even and target cost per purchase and ROAS (cash-on-delivery
  refusals included).
- **Connected accounts:** `agent/workspace_context.py` adds a live status block, such as
  "Shopify: connected, store my-store.myshopify.com" or "Meta: not connected", to the system
  prompt of the main agent and every subagent. It is re-read from the database each run and
  never includes credentials. Tools marked `@requires_connector("shopify")` stay hidden until
  that account is connected.
- **Filesystem:** `/workspace/*` is per-conversation scratch. `/memories/AGENTS.md` persists per
  workspace in the LangGraph store and is loaded into every conversation.
- **State:** LangGraph Postgres checkpointer (thread = conversation) + Postgres store
- **Built in from Deep Agents:** summarization, tool-call patching, Anthropic prompt caching

## Layout

```
backend/
  app/
    api/            HTTP only: auth, connectors, models, conversations, runs (SSE, cancel, approvals)
    agent/          factory, model catalog + factory, runner, stream translator, transcript, prompts
    services/       accounts, connectors, event bus, runs
    integrations/   Shopify Admin GraphQL + Meta Graph clients
    sandbox/        per-conversation sandbox (Fly Machines driver, router)
    tools/          shopify_write / meta_write (approval required)
    db/             SQLAlchemy models, session
    runtime.py      process-wide objects (agent, event bus, run tasks)
  alembic/          migrations (LangGraph's own tables are excluded)
  tests/            auth, connectors, full chat turns, cancel, approvals
sandbox/            sandbox image (Dockerfile, init.sh firewall, fly.toml), roarr SDK
scripts/            deploy-sandbox.sh
frontend/
  src/pages/        SignUp, Login, Connectors, Chat
  src/components/   AppShell, chat/{Parts, TodoPanel, ApprovalCard, Composer}
  src/lib/          api client, auth context, transcript fold, SSE hook
```

## Known Phase 1 limits

- Agent runs execute inside the API process, so run **one** worker. A restart marks in-flight runs
  as failed. Moving runs to a worker queue is a later phase; the in-memory event bus already
  decouples readers from the run.
- One workspace per user in the UI (the API supports more).

## Deploy (Fly / Render)

- **Backend:** `fly deploy` in the repo root, where `fly.toml` is. Fly builds `backend/Dockerfile` on
  its own builders (no local Docker), from the repo root so the image can include the sandbox's
  `roarr` SDK for `SANDBOX_MODE=local`; the root `.dockerignore` sends only `backend/` and the SDK.
  One worker; set secrets from `backend/.env.production.example`.
- **Frontend:** `cd frontend && npm ci && npm run build`, host `dist` as a static site (or proxy `/api` to the backend).
- **Database:** managed Postgres (e.g. Supabase). Run migrations via the backend start command (`alembic upgrade head`).
- **Sandbox** (`SANDBOX_MODE=fly`), once:
  1. `fly apps create roarr-sandbox` (same organization as the backend).
  2. Give the backend a token that can manage only that app, without printing it:
     `fly secrets set SANDBOX_FLY_API_TOKEN="$(fly tokens create deploy -a roarr-sandbox)" -a roarr-ai --stage`
  3. `scripts/deploy-sandbox.sh`: builds and pushes the image and sets the backend's
     `SANDBOX_FLY_IMAGE`. Run it again whenever `sandbox/` changes.
  4. `SANDBOX_MODE = "fly"` in `fly.toml`, then `fly deploy`.

  The backend reaches sandboxes and they reach it over Fly's private network, which is why
  uvicorn listens on `::`. Costs: a Machine bills while it runs; suspended ones bill only for
  storage until they're destroyed.
- **Files:** set `S3_BUCKET` (local disk is ephemeral).
