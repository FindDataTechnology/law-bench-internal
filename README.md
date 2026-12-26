# law-bench · Chinese legal contract drafting and evaluation workbench

> **Part of the [Lex line (寻数·识律)](https://www.finddatatech.cloud/products/lex)** — Law made understandable — for practitioners and the public alike.
>
> [English](README.md) · [简体中文](README.zh-CN.md)

<!-- deploy-location -->
> **Deploy manifests are not in this repo.** Cluster manifests live in `fd-infra-deploy/all-services/law-bench/`.
> On 2026-11-21 the leftover `deploy/` was deleted — it had drifted from the deploy repo, and ArgoCD always reads the deploy repo's copy.

[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml)
[![PostgreSQL](https://img.shields.io/badge/store-PostgreSQL-336791)](src/settings.py)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**law-bench** is the contract evaluation and drafting base of the "[FindData · Lex](#about-finddata-lex)" legal-AI product line: it maintains a **statute-anchored clause corpus**, assembles contracts through **tag-driven composition**, measures contract quality with **LLM review (rubric scoring)**, and iterates through a **self-healing pipeline** and **prompt A/B comparison** — drafting, evaluation, and improvement close the loop in one place.

> A neighboring contract generator produces "the draft"; law-bench measures "the draft": every change to a drafting strategy must pass quantitative rubric verification before it is merged.

## Core capabilities

| Capability | Description |
|---|---|
| **Clause corpus** | 66 contract master templates, 41 of which carry seed clauses ([data/clause_seeds/](data/clause_seeds/), 41 YAML files measured 2026-11-12), with statute citations, tag dimensions (scenario, stance, etc.), three-level provenance (base / tagged / custom), and a human review workflow |
| **Tag-driven assembly** | Assemble a master by contract type + tag combination; slots (`{{slot}}`) filled by LLM or rules; output Markdown / DOCX / PDF |
| **LLM review** | rubric × criteria judged one by one (PASS/FAIL + reason), multiple reviewer models in parallel, 429/503 backoff — rate limiting must never become a criterion FAIL |
| **Self-healing pipeline** | `generate → fill → evaluate → improve` iterated to target (driven by LangGraph); the best iteration is persisted automatically |
| **Prompt A/B comparison** | compare runs: many prompts × many drafts, producing a criteria × prompts pass-rate matrix |
| **Statute catalog** | 30k+ Chinese legal entries (alias normalization, article-level citation resolution, successor mapping for repealed laws); article-level citations can be embedded when generating contracts |
| **Human review** | Blind labeling of review conclusions, label-consistency QC, gold export |
| **Multiple access paths** | Web workbench (OIDC login), public read-only API (X-API-Key + rate limit), MCP server (37 tools), CrewAI CLI |

## System architecture

```
                    ┌────────────────────────────────────────────┐
                    │                access layer                │
   Web workbench ───┤  src/web/app.py   (Logto OIDC login + RBAC) │
   Public API ──────┤  src/web/public_app.py (API Key + rate limit)│
   MCP server ──────┤  fd-coding-law-bench-mcp/ (FastMCP, 37 tools)│
   CLI ─────────────┤  main.py (CrewAI multi-agent drafting)      │
                    └───────────────┬────────────────────────────┘
                                    │
        ┌───────────────┬───────────┴──────────┬─────────────────┐
        ▼               ▼                      ▼                 ▼
  PostgreSQL      S3-compatible object store  LLM (OpenAI-compatible   Elasticsearch
  (clauses/rubric/ (RustFS/MinIO,             endpoint: Ark/OpenRouter/  (optional, clause
   prompt/eval      contract artifacts and     self-hosted relay),        chunk RAG retrieval)
   run records;     templates; reads           per-role intake/drafter/
   idempotent       minio_* env vars)          auditor/judge models
   auto-create)
```

- **PostgreSQL** is the only required external service: all tables are created idempotently with `CREATE TABLE IF NOT EXISTS`, auto-created on first run, no migration scripts.
- **Object storage** holds contract artifacts (DOCX/PDF) and master templates; any S3-compatible service (RustFS, MinIO, etc.) works.
- **LLM** is reached through any OpenAI-compatible endpoint; drafting (intake / drafter / auditor) and review (judge) can specify separate models and temperatures.
- **Elasticsearch** (optional) supports clause-chunk RAG retrieval; if unconfigured, retrieval degrades and everything else is unaffected.
- **Logto** (optional, [docs.logto.io](https://docs.logto.io)) is only needed for Web workbench login; CLI / MCP / the evaluation pipeline do not depend on it.

## Quick start

### Prerequisites

- Python 3.12–3.13 and [uv](https://docs.astral.sh/uv/)
- PostgreSQL 15+ (required)
- Optional: S3-compatible object storage (artifact rendering), Elasticsearch (RAG), Logto (Web login)

### Steps

```bash
# 1. Install dependencies
uv sync

# 2. Configure the environment
cp .env.example .env
#    Required: OPENAI_API_KEY / OPENAI_API_BASE (any OpenAI-compatible endpoint)
#              database_url (PostgreSQL DSN)
#    Optional (object storage, RAG, Logto, model roles) per the .env.example comments

# 3. Create the database (schema auto-created on first run)
createdb law_bench

# 4. Draft a contract via CLI (CrewAI multi-agent: intake → draft → audit)
uv run python main.py "Draft a sales contract, seller is a tech company, buyer is a trading company, subject is office equipment procurement" out.md

# 5. Run tests (conftest creates/tears down a per-test database from database_url)
uv run pytest
```

### Start the Web workbench

The Web workbench uses a **login gate (fail-closed)**: with no OIDC configured the process refuses to start. Stand up a Logto (or any OIDC-compatible IdP) and complete `.env`:

```bash
LOGTO_ENDPOINT=https://your-logto-host        # no /oidc suffix
LOGTO_CLIENT_ID=...                           # Logto application ID
LOGTO_CLIENT_SECRET=...
LOGTO_REDIRECT_URI=http://localhost:8010/auth/callback
LOGTO_SCOPES=openid profile email content:read content:write admin
LOGTO_API_RESOURCE=https://your-api-resource  # Logto API Resource identifier
AUTH_SESSION_SECRET=$(openssl rand -hex 32)   # stable random string; rotating invalidates all sessions
APP_BASE_URL=http://localhost:8010

uv run uvicorn src.web.app:app --port 8010
```

#### Local / FACET-managed deployment (no Logto)

When FACET owns the user session (local pack deployment), switch auth to the
trusted gateway channel. FACET stamps `x-forwarded-email` /
`x-forwarded-groups` plus the shared `x-cloud-gateway-secret` on the upstream
hop; Logto discovery/JWKS is never contacted. The secret is still mandatory —
missing or wrong secret is a hard 401 (fail-closed):

```bash
AUTH_MODE=facet
FACET_GATEWAY_SECRET=$(openssl rand -hex 32)  # shared with FACET's bench kernel proxy
# FACET_ADMIN_GROUPS=admin,owner,owners      # optional; groups mapped to admin scope
# database_url=postgresql://facet:...@127.0.0.1:5432/zhiyantai  # same shared PG instance
# Kernel-only surface managed by FACET (recommended for local FACET deployments):
uv run uvicorn src.web.kernel_app:app --port 8010
# Full legal product surface (kernel + legal domain pack):
# uv run uvicorn src.web.app:app --port 8010
```

Two ASGI apps share the auth/locale/error scaffolding (`src/web/app_core.py`) but
mount disjoint route sets:

- `src.web.kernel_app:app` — domain-agnostic evaluation kernel only: rubrics,
  prompts, compare/evaluate/harbor, domain console (`/d`), authoring, human
  review, promotion, distribution, assets, API keys. It never imports
  `packs.legal.web`; legal-business URLs (`/contracts`, `/clauses`,
  `/law-info`, `/workspace`, `/solution`, `/packs`) are 404. FACET's
  `BENCH_KERNEL_CMD` default targets this app.
- `src.web.app:app` — full deployment app composed from the kernel routers
  (`src/web/kernel_routes.py`) plus the legal domain pack
  (`packs/legal/web/include_legal_routers`). Legal business routes live in the
  pack, not in the kernel.
- `src.web.public_app:app` — China read-only public API subset, also mounting
  the legal read-only routers from `packs.legal.web`.

### Start the MCP server (agent access)

```bash
# See fd-coding-law-bench-mcp/README.md (documents all 37 tools)
uv run --project . python -m fd_coding_law_bench_mcp
```

### Retired sub-project

`contract-review-agent/` (a LangGraph contract-review service) moved to the workspace `attic/` on 2026-11-24. It was never deployed, its front end no longer uses CopilotKit, and it was a second invention of the platform's agent-team concept; its `agent_runs` table was merged into the platform's run-ledger concept. See change `domain-first-mcp`.

## Layout

```
src/
  bench/          knowledge-evaluation platform kernel (domain-agnostic: knowledge units, tier guards, domain pack registration, deterministic data channel)
  clauses/        clause library (seed import, three-level assembly, tags, review workflow)
  contracts/      contract generation and artifacts (Markdown/DOCX/PDF, slot filling)
  eval/           LLM review (rubric CRUD, multi-reviewer scoring, compare, self-healing pipeline, human review)
  law_catalog/    statute catalog (aliases, article citation resolution, successor relations, audit; implementation lives in packs/legal, this is a compatibility shim)
  search/         clause-chunk RAG (Elasticsearch, optional)
  web/            FastAPI apps: kernel-only kernel_app.py, full app.py, public_app.py; shared scaffolding in app_core.py
  settings.py     all configuration (env vars only, no built-in default passwords)
packs/
  legal/          legal domain pack (pack.yaml declaration + statute catalog implementation + domain component list)
    web/          legal business routes (contracts / clauses / statute catalog / law workbench / solution dashboard)
data/
  clause_seeds/   41 contract seed clause sets (YAML; 66 master templates total)
  finetune/       fine-tuning data-pipeline schema and artifacts (see 微调说明.md)
db/               built-in seeds (rubric/standards/prompts, including Harbor v0.20.0 derived rules)
fd-coding-law-bench-mcp/   FastMCP server (37 tools, wrapping src.* in place)
(contract-review-agent/ retired, moved to the workspace attic/)
paper/            law-bench methodology papers (draft and experimental data)
contracts/        blank contract template samples (docx generation scripts)
docs/             design and operations docs (evaluation system, assembly logic, pipeline architecture, V4 results…)
tests/            pytest suite (runs against local PG, no external network dependency)
```

> This repo is the open-source face of law-bench: the kernel (`src/bench`, domain-agnostic, guarded by the domain gate `tests/test_kernel_domain_free.py`) + domain-pack interface + legal domain pack + methodology papers. **Internal-only assets** (Wire connectors, internal corpora, gold datasets, customer data) live in [law-bench-internal](https://github.com/FindDataTechnology/law-bench-internal); the CI leak gate (`scripts/check_public_hygiene.py`, first fail-closed step in GitHub Actions and Jenkins) blocks internal-repo references and credential-shaped material. The repo also keeps the team's own deploy and change-management config (`deploy/`, `argocd/`, `Jenkinsfile`, `openspec/`); open-source deployment uses the root `Dockerfile` (one image; serves the full app by default, or the read-only public API when `PUBLIC_API=1`).

## Document index

- [docs/evaluation-system.md](docs/evaluation-system.md) — evaluation system design
- [docs/tag-driven-assembly.md](docs/tag-driven-assembly.md) — tag-driven assembly
- [docs/pipeline-architecture.md](docs/pipeline-architecture.md) — self-healing pipeline architecture
- [docs/contract-generation-logic.md](docs/contract-generation-logic.md) — contract generation logic
- [docs/v4-final-results.md](docs/v4-final-results.md) — V4 full evaluation results
- [docs/web-usage-guide.md](docs/web-usage-guide.md) — Web workbench guide
- [docs/api_instruction.md](docs/api_instruction.md) / [docs/api-evaluate.md](docs/api-evaluate.md) — public API usage
- [微调说明.md](微调说明.md) — fine-tuning data pipeline
- [fd-coding-law-bench-mcp/README.md](fd-coding-law-bench-mcp/README.md) — MCP tool overview

## Security notes

- All credentials go through env vars (`.env`, gitignored); **the repo contains no built-in passwords or keys** — `.env.example` holds placeholders only.
- Web workbench is fail-closed: refuses to start without OIDC; session cookies are signed by `AUTH_SESSION_SECRET`.
- The public API stores API Keys as salted hashes and rate-limits with an in-process token bucket.
- Contract text is sensitive: evaluation telemetry is off by default (`DEEPEVAL_TELEMETRY_OPT_OUT=true`).

## About FindData · Lex

law-bench is the contract evaluation and drafting base of **FindData · Lex** (the FindData legal-AI product line), maintained by the FindData team ([FindDataTechnology](https://github.com/FindDataTechnology)). The Lex line's outward services deploy on `*.finddatatech.cloud`; this repository is the open-source version of its core engine and workbench, with the public mirror at [FindDataTechnology/law-bench](https://github.com/FindDataTechnology/law-bench).

## Matter-artifact contract (shared across repos)

This repo's 19 legal commercial tools (assembly / clauses / statute citations / review) must satisfy `../fd-lex/contracts/lex-artifact.schema.json` when registered as matter artifacts: four required fields `producer` / `refs` / `sha256` / `payload`, and conclusive outputs additionally need the three-piece `provenance` (`source` / `stable_id` / `as_of`). Output-structure declarations (`output_structure.declared` in `tool-surface.json`) must come from real-call capture, not from reading the code (change `lex-matter-spine`).

## License

[MIT](LICENSE) © 2026 FindDataTechnology (寻数·识律).
