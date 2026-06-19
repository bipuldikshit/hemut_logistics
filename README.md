# Hemut Logistics — Real-Time Collaboration Platform

> A Slack-style collaboration platform for logistics teams - channels, DMs, real-time messaging, shipment tracking, and three AI features, built to production-grade standards.

![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js_14-000000?logo=next.js&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-DC382D?logo=redis&logoColor=white)

---

## 🏗️ Architecture

```
┌──────────────────────┐        ┌──────────────────────────────┐        ┌─────────────────┐
│                      │ XHR    │                              │        │                 │
│   Next.js 14         │───────►│   FastAPI (async)            │───────►│   PostgreSQL    │
│   (App Router)       │        │                              │        │   (Primary DB)  │
│                      │ WS     │  ┌─────────────────────────┐ │        └─────────────────┘
│   ┌───────────────┐  │◄──────►│  │  WebSocket Manager      │ │
│   │  XHR wrapper  │  │        │  │  auth + heartbeat       │ │        ┌─────────────────┐
│   │  (no fetch)   │  │        │  └──────────┬──────────────┘ │───────►│    Redis        │
│   └───────────────┘  │        │             │ pub/sub        │        │  pub/sub+cache  │
│                      │        │  ┌──────────▼──────────────┐ │        └─────────────────┘
│   ┌───────────────┐  │        │  │  Redis Pub/Sub Fan-out  │ │
│   │  WS Client    │  │        │  └─────────────────────────┘ │        ┌─────────────────┐
│   │  (reconnect + │  │        │                              │───────►│  Google Gemini  │
│   │   heartbeat)  │  │        │  ┌─────────────────────────┐ │        │  1.5 Flash      │
│   └───────────────┘  │        │  │  AI Service             │ │        └─────────────────┘
│                      │        │  │  Summarize / Q&A /      │ │
└──────────────────────┘        │  │  Entity Extraction      │ │        ┌─────────────────┐
                                │  └─────────────────────────┘ │───────►│  Webhooks       │
                                │                              │        │  (External)     │
                                └──────────────────────────────┘        └─────────────────┘
```

### Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| **XHR not fetch/axios** | Assignment requirement. The wrapper exposes the full lifecycle — `onload`, `onerror`, `ontimeout`, `onabort`, `onprogress`, `upload.onprogress`, and `AbortSignal`. Modern libraries hide this. |
| **Redis pub/sub + PostgreSQL** | PostgreSQL durably stores all data. Redis solves what Postgres can't: when WebSocket connections are spread across multiple workers, a message posted on worker A must reach users on worker B. Redis pub/sub broadcasts to all workers. It also handles presence TTLs and unread counters with O(1) operations. |
| **Cursor-based pagination** | More reliable than offset-based for real-time streams where new messages constantly shift row positions. |
| **Gemini 1.5 Flash** | Free API tier, fast response times, strong instruction following. Replaced OpenAI since the assignment doesn't mandate a specific provider. |
| **Stale-closure fix via `useRef`** | React WS handlers captured stale `selectedChannel` values. Storing current channel in a `useRef` ensures WS callbacks always see the live value — a pattern any senior frontend engineer should know. |
| **Optimistic UI updates** | Sent messages appear instantly (before the WS echo), then get replaced by the server response. Failures roll back gracefully. |

---

## ✨ Features

### Required Features (all implemented)

| Feature | Implementation |
|---------|---------------|
| Login / Register | DB-backed credentials, bcrypt hashing, JWT tokens |
| Channel list + sidebar | `#channel` items with unread badge counts |
| Channel message view | Real-time messages, grouped by sender, with timestamps |
| Direct Messages (1:1) | `POST /api/channels/dm` — creates or retrieves existing DM |
| Presence indicators | Online / Away / Offline dots on every avatar |
| Shipment surface | `/shipment <id>` slash command + preview cards + sidebar |
| XHR (no fetch/axios) | `frontend/src/lib/xhr.ts` — full lifecycle wrapper |
| WebSocket real-time | Auth'd WS with reconnection, heartbeat, message ordering |
| Typing indicators | Broadcast typing start/stop with 2s timeout auto-stop |
| Unread counts | Redis counters + DB fallback per channel |

### Optional / Bonus Features (all implemented)

| Feature | Implementation |
|---------|---------------|
| **Webhooks** | Auto-fires when messages mention shipment keywords; full CRUD API at `/api/webhooks` |
| **Message Search** | `GET /api/channels/{id}/messages/search?q=<term>` + frontend search bar with debounce and highlighted results |
| **Notification badges** | Unread count badge per channel, cleared on read |
| **Docker setup** | Full `docker-compose.yml` with health checks |
| **Three AI features** | Summarization + RAG Q&A + Entity Extraction (see below) |

---

## 🧠 AI Feature Deep Dive

### Why these three features?

**The core logistics user pain**: Dispatchers, fleet managers, and warehouse ops lose significant time to two problems:
1. **Catching up** after being away — overnight channels can have 100+ messages
2. **Finding specific facts** — "What's the ETA for HMT-2024-003?" buried in conversation
3. **Missing escalations** — critical delays or urgent requests getting lost in message volume

Each AI feature directly addresses one of these.

---

### Feature 1: Thread Summarization ("Catch me up")

**What it does**: Summarizes the last 24 hours of a channel's activity into a structured brief highlighting:
- 📦 Shipment updates with tracking numbers and status
- ⚠️ Delays and escalations
- 📍 ETAs and delivery confirmations
- ✅ Action items and decisions
- 👥 Key participants

**How it's implemented**:
1. Fetches messages via DB query filtered by timestamp
2. Constructs a logistics-aware prompt with structured output instructions
3. Calls Google Gemini 1.5 Flash with the conversation as context
4. Returns the summary with source citations linking back to original messages
5. **Graceful fallback** (no API key): Extracts stats, participant names, and all `HMT-xxxx-xxx` tracking IDs from the text using regex — always returns useful data

**What would change in production**:
- Use embedding-based retrieval (pgvector) instead of sending all messages raw
- Stream the response via SSE for perceived performance
- Cache summaries in Redis with 15-minute TTL per channel
- Add per-user rate limiting (summarize max 5×/day)
- Evaluate with human-labelled examples to tune prompt quality

---

### Feature 2: RAG Q&A (`/ask <question>`)

**What it does**: Lets operators ask natural-language questions grounded in actual chat history and the shipment database:
- *"What is the ETA for HMT-2024-003?"*
- *"Who is handling the Mumbai customs issue?"*
- *"Which shipments are delayed this week?"*

**How it's implemented**:
1. Extracts keywords from the question (stopword filtering)
2. Retrieves relevant messages using `ILIKE` full-text search ranked by recency
3. Queries the shipment DB for matching records
4. Constructs a grounded prompt: `[Retrieved context] ... Answer the question: ...`
5. Returns the answer with citations (sender, timestamp, message preview)
6. Explicitly labels AI-generated content in the UI

**Mitigating LLM failure modes**:
- **Hallucinated tracking numbers**: Model is only shown tracking IDs that exist in the DB
- **Wrong ETAs**: Source messages with timestamps are cited so users can verify
- **Fabricated status**: Shipment status is pulled from DB, not inferred
- **Prompt injection**: Retrieved content is clearly delimited as untrusted data, not instructions

**What would change in production**:
- Replace ILIKE with embedding similarity search (cosine distance on `text-embedding-004`)
- Add a vector store (Pinecone, pgvector) for efficient retrieval at scale
- Implement query rewriting to handle typos and synonyms
- Add confidence scoring to refuse low-certainty answers

---

### Feature 3: Entity Extraction (`🔍 Extract Entities` button)

**What it does**: Instantly surfaces all logistics entities from the last 24 hours:
- 📦 **Tracking IDs** (`HMT-\d{4}-\d{3}` pattern)
- 📄 **PO / BOL numbers** (`PO-12345`, `BOL-67890`)
- ⏰ **ETAs and time references** (`3 PM`, `tomorrow`, `Dec 5`)
- ⚠️ **Escalations** (messages containing: delayed, urgent, critical, stuck, customs hold, breakdown)
- ✅ **Action items** (messages containing: please, need to, must, follow up, confirm, notify)

**How it's implemented**:
1. Fast regex pass — no LLM required, runs in milliseconds
2. Deduplicates and structures results
3. Optional Gemini enrichment: if API key is configured, generates a narrative summary of the extracted entities
4. Returns structured JSON that the frontend renders as tagged chips and alert cards

**Why this matters for logistics**: A dispatcher returning from lunch can immediately see all active tracking IDs, any delayed shipments, and what they've been asked to do — without reading 50 messages.

**What would change in production**:
- Train a custom NER model (spaCy or fine-tuned BERT) on logistics domain data for better precision
- Add entity linking — connect extracted tracking IDs back to shipment DB records automatically
- Persist extracted entities so they're searchable across channels

---

### Production Considerations Summary

| Aspect | Current | Production |
|--------|---------|------------|
| Retrieval | Keyword ILIKE | Embedding-based (pgvector, Pinecone) |
| Caching | None | Redis TTL cache per channel per user |
| Streaming | Full response | SSE / WS chunks for perceived speed |
| Cost control | Unlimited | Per-user rate limits, token budgets |
| Accuracy | Prompt engineering | Fine-tuned model, eval pipeline |
| Privacy | All channel messages | Role-based context scoping |
| Extraction | Regex | Custom NER model (logistics domain) |

---

## 🚀 Quick Start

### Prerequisites
- Docker & Docker Compose (recommended)
- **Or**: Node.js 18+, Python 3.11+, PostgreSQL, Redis

### Docker (Recommended — one command)

```bash
git clone https://github.com/your-username/hemut-logistics.git
cd hemut-logistics

cp .env.example .env
# Optional: add your GEMINI_API_KEY in .env for full AI features
# Get a free key at https://aistudio.google.com/apikey

docker-compose up --build

# App: http://localhost:3000
# API Docs: http://localhost:8000/docs
```

### Manual Setup

**Backend:**
```bash
cd backend
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Requires PostgreSQL + Redis running locally
# Copy .env.example to .env and set DATABASE_URL and REDIS_URL

uvicorn app.main:app --reload --port 8000
# Tables are auto-created and seed data is loaded on first run
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev    # http://localhost:3000
```

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `postgresql+asyncpg://...` | PostgreSQL async connection string |
| `DATABASE_URL_SYNC` | `postgresql://...` | Sync connection string (for Alembic) |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection URL |
| `JWT_SECRET` | *(change in production)* | Secret for JWT signing |
| `JWT_EXPIRY_MINUTES` | `1440` | Token expiry (24 hours) |
| `GEMINI_API_KEY` | `""` | Google Gemini API key (optional, graceful fallback) |
| `GEMINI_MODEL` | `gemini-1.5-flash` | Gemini model to use |
| `WEBHOOK_URL` | `""` | External webhook endpoint (optional) |
| `CORS_ORIGINS` | `http://localhost:3000` | Allowed CORS origins |

---

## 👤 Demo Accounts

Seeded automatically on first run (password: `password123`):

| Username | Display Name | Role |
|----------|-------------|------|
| `dispatcher_jane` | Jane Chen | Dispatch Coordinator |
| `driver_mike` | Mike Rodriguez | Fleet Driver |
| `warehouse_raj` | Raj Patel | Warehouse Manager |
| `manager_sarah` | Sarah Williams | Operations Manager |
| `ops_alex` | Alex Thompson | Operations Analyst |

Pre-joined channels: `#route-east`, `#route-west`, `#warehouse-mumbai`, `#ops-general`, `#delays-alerts`

---

## 🗃️ Database Schema

```
users
  id (PK, UUID), username (UNIQUE), email (UNIQUE), password_hash,
  display_name, avatar_url, status, created_at
  indexes: idx_username, idx_email

channels
  id (PK, UUID), name, description, is_dm, created_by (FK→users), created_at
  indexes: idx_name, idx_is_dm

memberships
  id (PK, UUID), user_id (FK→users), channel_id (FK→channels),
  joined_at, last_read_at
  constraints: UNIQUE(user_id, channel_id)
  indexes: idx_membership_user_channel (composite)

messages
  id (PK, UUID), channel_id (FK→channels), sender_id (FK→users),
  content (TEXT), message_type (text|system|ai|shipment),
  metadata (JSONB), created_at
  indexes: idx_message_channel_created (channel_id, created_at) — for pagination

shipments
  id (PK, UUID), tracking_id (UNIQUE), origin, destination,
  status (in_transit|delivered|delayed|customs_hold|pending),
  eta, carrier, weight_kg, items (JSONB), notes, created_at, updated_at
  indexes: idx_tracking_id

webhook_configs
  id (PK, UUID), url, event_type, is_active, created_at
  indexes: idx_event_type
```

---

## 📡 API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/auth/register` | Register with username, email, password |
| `POST` | `/api/auth/login` | Login → JWT token |
| `GET` | `/api/auth/me` | Get current user from token |
| `GET` | `/api/channels` | List joined channels + unread counts |
| `POST` | `/api/channels` | Create channel (auto-joins creator) |
| `GET` | `/api/channels/browse/all` | Browse all public channels |
| `GET` | `/api/channels/{id}` | Channel details + member list |
| `POST` | `/api/channels/{id}/join` | Join channel + system message |
| `POST` | `/api/channels/{id}/leave` | Leave channel + system message |
| `POST` | `/api/channels/dm` | Create or retrieve 1:1 DM |
| `GET` | `/api/channels/{id}/messages` | Paginated message history (cursor-based) |
| `POST` | `/api/channels/{id}/messages` | Send message → Redis pub/sub broadcast |
| `POST` | `/api/channels/{id}/read` | Mark as read (clear unread counter) |
| `GET` | `/api/channels/{id}/messages/search` | Full-text message search (`?q=term`) |
| `GET` | `/api/shipments` | List all mock shipments |
| `GET` | `/api/shipments/{tracking_id}` | Look up shipment by tracking ID |
| `GET` | `/api/users` | List users (for DM user picker) |
| `POST` | `/api/ai/summarize/{channel_id}` | AI thread summary (last N hours) |
| `POST` | `/api/ai/ask` | RAG Q&A over chat history + shipment DB |
| `POST` | `/api/ai/extract/{channel_id}` | Entity extraction (tracking IDs, ETAs, escalations) |
| `GET` | `/api/webhooks` | List webhook configurations |
| `POST` | `/api/webhooks` | Create webhook |
| `DELETE` | `/api/webhooks/{id}` | Delete webhook |
| `WS` | `/ws?token=<jwt>` | WebSocket: auth, messages, presence, typing |

### WebSocket Event Types

| Direction | Type | Payload |
|-----------|------|---------|
| Server→Client | `message.new` | Full message object with sender |
| Server→Client | `presence.update` | `{user_id, status}` |
| Server→Client | `presence.sync` | `{user_id: status, ...}` for all online users |
| Server→Client | `typing.start` | `{user_id, username, channel_id}` |
| Server→Client | `typing.stop` | `{user_id, username, channel_id}` |
| Server→Client | `heartbeat_ack` | Response to client heartbeat |
| Client→Server | `heartbeat` | Keep-alive (refreshes presence TTL) |
| Client→Server | `typing.start` | `{channel_id}` |
| Client→Server | `typing.stop` | `{channel_id}` |
| Client→Server | `presence.update` | `{status: online|away|offline}` |

---

## 🧪 Testing

```bash
cd backend

# Full suite
pytest tests/ -v --asyncio-mode=auto

# Individual suites
pytest tests/test_auth.py -v          # 8 tests — auth flows
pytest tests/test_channels.py -v      # 5 tests — CRUD, join/leave, DMs
pytest tests/test_messages.py -v      # 5 tests — send, paginate, search
pytest tests/test_ai.py -v            # 5 tests — AI features with mocked LLM

# Expected result:
# 24 passed, 40 warnings in ~13s
```

### Test Design

- **No external services**: SQLite replaces PostgreSQL, an in-memory mock replaces Redis
- **AI tests use `set_mock_mode(True)`**: Returns deterministic responses without any API call — tests are fast, free, and reproducible in CI
- **JSONB → JSON swap**: Applied at import time so SQLite handles the PostgreSQL JSONB columns transparently
- **Failure paths covered**: Auth errors (wrong password, duplicate username), membership checks (403 on non-member), validation errors (empty messages, short passwords)

---

## 🔧 Real-Time Correctness

### Message Ordering
Messages are stored with `created_at` timestamps and fetched in chronological order. The WebSocket delivers new messages in real-time; pagination loads older messages prepended to the list.

### WebSocket Reconnection
The client implements exponential backoff reconnection (`websocket.ts`):
- Initial reconnect: 1 second
- Max backoff: 30 seconds
- Heartbeat every 30 seconds to maintain presence TTL

### Stale Closure Fix
React `useEffect` closures capture values at creation time. The `selectedChannel` ref pattern ensures WS message handlers always route to the correct channel:
```typescript
const selectedChannelRef = useRef<Channel | null>(null);
selectedChannelRef.current = selectedChannel; // always synced
// WS handler reads from ref, not stale closure
if (data.channel_id === selectedChannelRef.current?.id) { ... }
```

### Presence Management
- `set_presence(user_id, "online")` writes to Redis with 60s TTL
- Heartbeats refresh the TTL every 30s
- On disconnect, `remove_user_presence` clears the key immediately
- `presence.sync` fires on every new WS connection, sending current status of all online users

---

## 🔒 Security Notes

| Concern | Implementation |
|---------|---------------|
| Password storage | bcrypt hashing via `passlib` |
| JWT | HS256 signed, 24h expiry |
| SQL injection | SQLAlchemy parameterized queries throughout |
| Auth enforcement | Every API endpoint and WS connection validates JWT |
| Sender trust | Server derives sender from JWT — clients cannot spoof sender_id |
| CORS | Configurable whitelist via `CORS_ORIGINS` env var |
| Prompt injection | Retrieved chat content is marked as untrusted data in AI prompts |
| **Production note** | JWT in localStorage is a trade-off for simplicity. Production should use httpOnly cookies with CSRF protection |

---

## 📁 Project Structure

```
hemut-logistics/
├── backend/
│   ├── app/
│   │   ├── api/          # REST endpoints (auth, channels, messages, shipments, ai, webhooks)
│   │   ├── core/         # Config, security, Redis client
│   │   ├── db/           # SQLAlchemy models, session, seed data
│   │   ├── schemas/      # Pydantic request/response schemas
│   │   ├── services/     # Business logic (AI, presence, webhooks)
│   │   ├── websocket/    # WS manager + handlers
│   │   └── main.py       # FastAPI app factory
│   ├── tests/            # pytest test suite
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── app/
│       │   ├── chat/     # Main workspace (layout + CSS)
│       │   ├── login/    # Login page
│       │   └── register/ # Register page
│       ├── context/      # AuthContext, WebSocketContext
│       └── lib/          # XHR wrapper, type definitions, WS client
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## 🐋 Docker Services

| Service | Image | Port | Purpose |
|---------|-------|------|---------|
| `postgres` | postgres:15 | 5432 | Primary database |
| `redis` | redis:7 | 6379 | Pub/sub + caching |
| `backend` | (built) | 8000 | FastAPI API + WS |
| `frontend` | (built) | 3000 | Next.js UI |

Health checks ensure backend only starts after postgres and redis are ready.

---

## 📄 License

MIT
