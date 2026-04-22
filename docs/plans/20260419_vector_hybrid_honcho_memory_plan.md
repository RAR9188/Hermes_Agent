# Plan: Advanced Vector Hybrid Memory Provider (Qdrant / Pinecone + FTS + Honcho dialectic hooks)

**Date**: 2026-04-19  
**Role**: @plan-master  
**Constitution**: `.cursorrules` V6.1 — artifacts in English; no absolute paths in commits; sync via `git pull <local Official_Hermes_Mirror> main` only.

---

## Phase 0 — Cross-repo sniff ([Step 3] verdict)

| Source | Finding |
|--------|---------|
| `Master_Ledger.md` | **No** ledger row titled vector / Qdrant / Pinecone / hybrid memory provider. **#022** (OPEN): duplicate `builtin` rejection in `agent/memory_manager.py` + `tests/agent/test_memory_provider.py` — **coordinate**: extend tests without rewriting #022 semantics. |
| `GitHub_Radar.md` | **#12410** *Hermes Memory V2 phase 1* — **CLOSED** (not an OPEN collision). **#12385** OPEN: memory nudge failures in gateway — hybrid `prefetch` must not assume background review always succeeds. Align error handling with resilient paths. |

**Decision**: **Blue ocean** for a dedicated **VectorHybrid** external provider + backend abstraction. **Before coding**: append ledger entry (“免战牌”) after first meaningful commit per constitution; do not scope-steal #022.

**Workstation**: Edits **only** under the active workspace folder (`Alpha_01`). Do **not** enter `Official_Hermes_Mirror`; pull upstream via mirror **into** this repo: `git checkout main` → `git pull E:\MyPROJECT\NousPR\Official_Hermes_Mirror main` → `git checkout -b feat/vector-hybrid-memory`.

---

## Phase 1 — Repo reality (digest)

- **ABC name**: upstream uses **`MemoryProvider`** in `agent/memory_provider.py` — there is **no** `BaseMemoryProvider`; the implementation class should be named e.g. **`VectorHybridMemoryProvider`** (file may be `vector_hybrid.py` under the plugin package; avoid misleading `src/memory/` paths).
- **Registration**: plugins live in **`plugins/memory/<name>/`** with `register()` / discovery — see `plugins/memory/honcho/`, `plugins/memory/retaindb/`.
- **Hard constraint**: **`MemoryManager`** allows **one** non-builtin external provider. **Vector + Honcho dialectic “at the same time”** cannot be two separate `memory.provider` entries without an **RFC / manager change**. Mitigations for this plan:
  - **A (preferred for MVP)**: `VectorHybridMemoryProvider` is **the** external provider; it **optionally calls Honcho HTTP/API** internally for dialectic summaries if `honcho.enabled` sub-block is set (composition), **or**
  - **B**: Ship vector as **hooks inside** existing Honcho plugin (larger blast radius on `plugins/memory/honcho/`).
- **FTS5 already exists**: `hermes_state.py` (session FTS5), `tools/session_search_tool.py`, and **`plugins/memory/holographic/`** (`FactRetriever`: FTS5 → rerank). **Reuse patterns** from `plugins/memory/holographic/store.py` / `retrieval.py` rather than duplicating FTS5 DDL.
- **Embedding / rate limits**: optional deps + `importorskip`; batching and backoff; on failure → **fallback to FTS-only** retrieval (no crash).

---

## Phase 2 — Atomic tasks (file-level)

**[Step 1]** — Config schema  
- **Files**: Locate `memory:` / provider entries in `hermes_cli/config.py` (or YAML loader validators).  
- **Action**: Modify  
- **Details**: Add nested block e.g. `vector_hybrid:` with `backend: qdrant|pinecone|none`, connection fields via **env-backed** keys only, `embedding_model`, `fts_scope: session|plugin_store`, `honcho_bridge: bool` + credentials ref, `rate_limit_rps`, `eviction_policy`, `priority_source: honcho_user_model|fifo|ttl`. Invalid combo → log + disable vector path (keep FTS fallback).  
- **Verification**: Unit test: parse minimal YAML → dataclass/dict; unknown `backend` disables vector flags.

**[Step 2]** — `MemoryBackend` protocol (async embed + upsert + query)  
- **Files**: New `agent/vector_hybrid/backend.py` (protocol + factory). If >150 lines, split `agent/vector_hybrid/backends/qdrant.py`, `pinecone.py`, `noop.py`.  
- **Action**: Create  
- **Details**: `Protocol` or ABC: `async def embed_batch(texts: list[str]) -> Sequence[EmbeddingVector]`; `async def upsert(ids, texts, vectors, metadata)`; `async def query(vector, top_k, filter)`; `async def delete(ids)` optional. Factory reads config; returns **noop** when deps missing.  
- **Verification**: Async tests with `AsyncMock` clients; no network.

**[Step 3]** — FTS fusion layer  
- **Files**: New `agent/vector_hybrid/hybrid_retrieval.py`.  
- **Action**: Create  
- **Details**: Given `query`, run **parallel**: (a) vector `top_k`, (b) FTS candidate pull — reuse **`FactRetriever`** patterns or thin wrapper around existing session search helpers **without** copying large chunks; merge with configurable score blend (`alpha * dense + (1-alpha) * fts_norm`); dedupe by chunk id; cap tokens for `prefetch()` output.  
- **Verification**: Deterministic test with stub vector results + stub FTS rows → stable ordering.

**[Step 4]** — Embedding service with rate limit + fallback  
- **Files**: `agent/vector_hybrid/embedder.py`.  
- **Action**: Create  
- **Details**: OpenAI-compatible or local embedder behind lazy import; token bucket / semaphore for `rate_limit_rps`; on `429`/transient errors → emit metric/log and set **fallback_mode=fts_only** for N seconds.  
- **Verification**: Mock sleep/rate limit; assert fallback flag toggles.

**[Step 5]** — Adaptive eviction  
- **Files**: `agent/vector_hybrid/eviction.py`.  
- **Action**: Create  
- **Details**: Policy interface: inputs `metadata` (priority score, last_access, size); if `priority_source: honcho_user_model`, read score from optional Honcho bridge response cache (populated in Step 7); evict lowest priority first under byte/TTL budget.  
- **Verification**: Pure unit tests on sorted eviction order.

**[Step 6]** — `VectorHybridMemoryProvider` plugin  
- **Files**: `plugins/memory/vector_hybrid/__init__.py`, `plugin.yaml`, optional `README.md`.  
- **Action**: Create  
- **Details**: Class implements **`MemoryProvider`**: `name` e.g. `vector_hybrid`; `is_available()` checks config + optional deps **without** network; `initialize()` builds backend + embedder + FTS bridge; `prefetch()` runs hybrid retrieval + formats concise block; `queue_prefetch()` optional warm cache; `sync_turn()` enqueue chunks for async upsert (non-blocking queue); `on_session_end()` triggers **post-task summarizer** pipeline (chunk → summary via configured small model or heuristic) → `upsert` summary row with high priority metadata; `on_pre_compress()` optional extract facts for compressor. Tools: optional `vector_hybrid_search` schema mirroring other plugins.  
- **Verification**: `tests/plugins/memory/test_vector_hybrid_provider.py` — lifecycle + mock backend.

**[Step 7]** — Honcho dialectic “nudge” bridge (optional composition)  
- **Files**: `plugins/memory/vector_hybrid/honcho_bridge.py` (new).  
- **Action**: Create  
- **Details**: If enabled, reuse **`plugins/memory/honcho/client.py`** patterns (import from honcho package) to fetch user-model / reasoning insights; merge short **dialectic nudge** string into `prefetch()` **after** hybrid hits (or interleave by score). If Honcho unavailable, skip silently (log once).  
- **Verification**: Mock Honcho client; assert nudge appears only when bridge returns data.

**[Step 8]** — Agent loop injection (post-task summarizer)  
- **Files**: Grep-driven: `run_agent.py` / `agent/` for `on_session_end`, completion hooks.  
- **Action**: Modify **minimally**  
- **Details**: Ensure when `memory.provider == vector_hybrid`, session end and/or turn-complete path invokes provider hooks already defined (`on_session_end`, `sync_turn`); avoid duplicating summarizer if an existing summarization utility exists — **call provider** only. Respect `agent_context` / `skip_memory` flags.  
- **Verification**: Integration test with stub provider registered (existing patterns in `tests/agent/test_memory_provider.py`).

**[Step 9]** — Wire discovery  
- **Files**: `plugins/memory/__init__.py` (or loader — mirror other plugins).  
- **Action**: Modify  
- **Details**: Export plugin name so `load_memory_provider("vector_hybrid")` resolves.  
- **Verification**: `discover_memory_providers()` includes new name when package present.

**[Step 10]** — Dependencies  
- **File**: `pyproject.toml`  
- **Action**: Modify  
- **Details**: Optional extras e.g. `[vector-qdrant]`, `[vector-pinecone]` — **not** default install.  
- **Verification**: Document extras in plugin README only (minimal).

**[Step 11]** — Docs (English, minimal)  
- **File**: `website/docs/developer-guide/memory-provider-plugin.md` or dedicated subsection if maintainers prefer.  
- **Action**: Modify  
- **Details**: Document single-slot constraint + composition with Honcho bridge; YAML keys; FTS fallback behavior.  
- **Verification**: Link-only sanity (optional).

**[Step 12]** — Tests & CI alignment  
- **Files**: New tests under `tests/plugins/memory/`; extend `tests/agent/test_memory_provider.py` only if registration interacts with **#022**.  
- **Action**: Create  
- **Verification**: `pytest tests/plugins/memory/test_vector_hybrid_provider.py -q -o addopts=` (local or CI).

**[Step 13]** — Branch hygiene + ledger  
- **Action**: After sync from mirror, work on `feat/vector-hybrid-memory`; after first push-ready commit, user runs ledger append with PR link **Phase 2** of `.cursorrules`.

---

## Phase 3 — Risk register

1. **Single external slot**: Document that users choose **either** standalone Honcho **or** VectorHybrid (with optional internal Honcho bridge), until MemoryManager supports multi-backend.  
2. **#022**: Do not weaken duplicate-builtin guard; add tests beside existing ones.  
3. **#12385**: Defensive logging if background nudge fails; never block turns.  
4. **Line budget**: Split modules to respect **150 LOC** discipline per workspace rules.

---

## Plan Master checkpoint

> **Plan Master 提示**: 以上为精确到文件级别的原子化任务拆解（路径已对齐当前仓库：`agent/memory_provider.py`、`plugins/memory/`、既有 **holographic** FTS 混合实现）。若确认无误，请回复 **「按计划执行」**，后续再按 `.cursorrules` 执行 Step 1 / 1.5 / 2 与编码闭环（含 test-sentinel 与记账）。
