# Plan: Pluggable Vector Memory Backend (Chroma / Pinecone / Qdrant + FAISS fallback)

**Date**: 2026-04-18  
**Role**: @plan-master (atomic breakdown)  
**Constitution**: `.cursorrules` V6.1 — code/commits English; no absolute paths in artifacts; sync via local mirror only.

---

## Phase 0 — Cross-repo sniff ([Step 3] complete)

| Source | Finding |
|--------|---------|
| `E:\MyPROJECT\NousPR\Master_Ledger.md` | No entry for Chroma / Pinecone / Qdrant / FAISS / vector memory. **#022** (OPEN) touches `agent/memory_manager.py` + `tests/agent/test_memory_provider.py` for *duplicate builtin registration* — **orthogonal** to a new vector plugin if we avoid rewriting that PR’s logic unless rebasing. |
| `E:\MyPROJECT\NousPR\GitHub_Radar.md` | No vector-store keywords. Related OPEN: **#11693** `fix(memory): honor config.yaml limits in registry-dispatched memory calls` — when wiring config, align with global memory limits semantics. |

**Verdict**: **Blue ocean** for a dedicated vector retrieval provider. **Collision guard**: do not claim the same PR scope as #022; after first commit, append `Master_Ledger.md` per constitution (“免战牌”) before parallel agents pick the same theme.

**Workstation rule**: All edits under `E:\MyPROJECT\NousPR\Alpha_01` only. Do **not** `cd` into `Official_Hermes_Mirror`. Before implementation: `git checkout main` then `git pull E:\MyPROJECT\NousPR\Official_Hermes_Mirror main`, then `git checkout -b feat/vector-memory-provider`.

---

## Phase 1 — Repo reality check (digest)

- Hermes uses **`agent/memory_provider.py`** (`MemoryProvider` ABC) and **`agent/memory_manager.py`** (orchestration). External backends live under **`plugins/memory/<name>/`** and are loaded via **`plugins.memory.load_memory_provider`** from `memory.provider` in config — **not** `src/memory/providers/` (adjust naming to upstream layout).
- **Hard constraint**: `MemoryManager.add_provider` allows **at most one non-builtin** external provider. The vector feature must either (1) be **the** selected `memory.provider`, or (2) require a **follow-up RFC** to add a second “auxiliary retrieval” slot (out of scope unless explicitly approved).
- Built-in SQLite / FTS path is separate (`MemoryStore` in `tools/memory_tool.py`); vector layer should **complement** via `prefetch` / `on_session_end` / optional tools, not duplicate full MEMORY.md writes unless specified.

---

## Phase 2 — Atomic task list (file-level)

**[Step 1]** — Design config surface  
- **File**: `hermes_cli/config.py` (or the module that defines / validates `memory` dict — locate existing `memory` schema)  
- **Action**: Modify  
- **Details**: Add optional `vector_store:` block, e.g. `type: chroma|pinecone|qdrant|faiss`, `path`, `collection`, `api_key` (env ref only), `embedding_model`, TTL / size caps. No local disk absolute paths in defaults.  
- **Verification**: Load sample YAML in a unit test; invalid `type` raises clear validation or logs warning and disables vector.

**[Step 2]** — Backend protocol + registry  
- **File**: `agent/vector_memory_backend.py` (new, **kept &lt;150 lines per file** — split submodules if needed: `agent/vector_memory/chroma_backend.py`, `pinecone_backend.py`, …)  
- **Action**: Create  
- **Details**: Define small protocol / ABC: `async def upsert(ids, texts, embeddings)`, `async def query(vector, top_k)`, optional `delete_expired(ttl)`. Factory `build_vector_backend(cfg) -> Optional[VectorBackend]`.  
- **Verification**: `pytest` with mocked backends (no network); import smoke.

**[Step 3]** — AutoEmbedder hook  
- **File**: `agent/embedding_service.py` (new) or nested under `agent/vector_memory/embedder.py`  
- **Action**: Create  
- **Details**: Lazy import `sentence_transformers` or HTTP embedding provider behind `try/importorskip`; uniform `embed(texts: list[str]) -> ndarray`; rate-limit + batch size from config.  
- **Verification**: Test with `pytest.importorskip` + monkeypatched embedder returning fixed vectors.

**[Step 4]** — FAISS in-memory fallback  
- **File**: `agent/vector_memory/faiss_backend.py` (new)  
- **Action**: Create  
- **Details**: Optional dependency: if `faiss` / `faiss-cpu` absent, skip registration with log; in-memory index + docstore map; thread-safe or `asyncio.Lock` for mutations.  
- **Verification**: Unit test: upsert + query returns nearest neighbor with synthetic vectors.

**[Step 5]** — Chroma / Qdrant / Pinecone drivers (thin adapters)  
- **Files**: `agent/vector_memory/chroma_backend.py`, `qdrant_backend.py`, `pinecone_backend.py` (new)  
- **Action**: Create  
- **Details**: Each file &lt;150 lines; shared error wrapping; all optional deps behind import guards.  
- **Verification**: Mock client classes in tests (`unittest.mock.AsyncMock`).

**[Step 6]** — `MemoryProvider` plugin shell  
- **File**: `plugins/memory/vector_store/__init__.py` (new package name TBD: `vector_store` / `vectordb` — must not collide with existing dirs)  
- **Action**: Create  
- **Details**: Class implementing `MemoryProvider`: `name` e.g. `vector_store`; `is_available()` from config + deps; `initialize()` builds backend + embedder; `prefetch(query)` embeds query + `query()` + format snippet block; `get_tool_schemas()` optional `vector_memory_search` tool; `handle_tool_call` dispatches; `on_session_end` / skill-extraction hook: accept structured “facts” or last N messages slice → `upsert` with idempotent keys (`session_id` + hash).  
- **Details (concurrency)**: Instance-level `asyncio.Lock` for index mutations; TTL eviction policy in config.  
- **Verification**: `tests/plugins/memory/test_vector_store_provider.py` — long sequence of `prefetch`/`sync_turn` without race (stress with async test if present in suite).

**[Step 7]** — Wire `load_memory_provider`  
- **File**: `plugins/memory/vector_store/__init__.py` — export `register_memory_provider` per existing plugin contract (mirror `honcho` / `mem0` pattern).  
- **Action**: Modify / create sibling registration if required by discovery.  
- **Verification**: `discover_memory_providers()` lists new name when deps installed.

**[Step 8]** — Skill / trajectory upsert hook  
- **File**: Locate skill extraction pipeline (grep `on_session_end`, `skill`, `trajectory` in `run_agent.py` / `agent/`)  
- **Action**: Modify **minimally**  
- **Details**: After extraction yields stable text chunks, call into vector provider hook (if active) — guard with `agent_context == "primary"` where appropriate; skip subagent noise if product decision says so, **or** enable for subagent with separate `collection_suffix` for long-running subagent scenario.  
- **Verification**: Integration-style test with stub `AIAgent` or existing memory tests pattern in `tests/agent/test_memory_provider.py`.

**[Step 9]** — Documentation (English only in repo)  
- **File**: `website/docs/...` or `README` fragment only if project already documents memory — **minimal** new subsection describing `memory.provider: vector_store` + `vector_store` YAML.  
- **Action**: Create/Modify per existing doc layout.  
- **Verification**: Doc link check optional; no DLP paths.

**[Step 10]** — Dependencies  
- **File**: `pyproject.toml`  
- **Action**: Modify  
- **Details**: Add **optional** extras e.g. `hermes-agent[vector-chroma]`, `[vector-qdrant]`, etc. — avoid bloating default install (align with DuckDB/Polars skill pattern).  
- **Verification**: `pip install -e ".[vector-faiss]"` dry path documented; CI uses existing matrix.

**[Step 11]** — Tests (test-sentinel alignment)  
- **Files**: `tests/plugins/memory/test_vector_store_provider.py`, extend `tests/agent/test_memory_provider.py` if registration interacts with #022 behavior.  
- **Action**: Create / Modify  
- **Verification**: `pytest tests/plugins/memory/test_vector_store_provider.py -q -o addopts=` (per `.cursorrules` CI offload if local env thin).

**[Step 12]** — Branch + ledger  
- **Action**: `git checkout -b feat/vector-memory-provider` after main sync; after first meaningful commit, prepare `Master_Ledger` append (user supplies PR link post-push per Phase 2 constitution).

---

## Phase 3 — Risk register

1. **Single external slot**: Users cannot run Honcho + vector simultaneously without manager change — document and optionally ticket follow-up.  
2. **#022 / #11693**: Rebase early; avoid conflicting edits to duplicate-provider guard unless coordinated.  
3. **Embedding size / latency**: Default to lazy model load; cap batch size for gateway.  
4. **Subagent long runs**: Use distinct metadata `parent_session_id` already in `initialize` kwargs for scoping.

---

## Plan Master checkpoint

> **Plan Master 提示**: 以上为精确到文件级别的原子化任务拆解（已按真实仓库路径修正 `plugins/memory/` 与 `agent/`）。若确认无误，请回复 **「按计划执行」**，后续再按 `.cursorrules` 执行 Step 1/1.5/2 与编码闭环（含 test-sentinel 与记账）。
