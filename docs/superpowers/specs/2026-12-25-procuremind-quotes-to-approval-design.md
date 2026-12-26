# ProcureMind: Quotes-to-Approval Design

Date: 2026-12-25. Status: approved 2026-12-25.

Items marked **(call)** were decided by the design author and are open to change.

## 1. Intent

ProcureMind is a portfolio project that shows production-grade AI agent engineering on a real procurement problem. This first milestone is one complete workflow:

> Create a purchase request, upload vendor quotation PDFs, extract structured data, compare vendors, get an evidence-backed recommendation, approve or reject it, and download the report.

It runs on reproducible synthetic data and needs no real enterprise system.

### Goals
- Every value that affects the decision is traceable to a place in a source document, or to a named person who entered it.
- Code does all arithmetic, eligibility checks and ranking.
- A person makes the purchasing decision.
- A measured evaluation shows how accurate extraction is.

### Non-goals for this milestone
Vendor discovery, RFQ generation and email, contract analysis, supplier risk, invoice matching, ERP integration, MCP servers, OCR and scanned PDFs, currency conversion, multiple tenants, cloud deployment.

### Anti-goals
- A wrong value shown as verified.
- A model-written number that reaches a total, a ranking or a report unchecked.
- A demo that only works on one hand-picked set of files.
- Empty agent folders or stubbed integrations that look finished.

## 2. Constraints
- Python 3.12, FastAPI, Pydantic, SQLAlchemy, PostgreSQL, LangGraph, Claude API, PyMuPDF.
- Next.js, TypeScript, Tailwind CSS, shadcn/ui.
- Docker Compose for local run; GitHub Actions for tests.
- One backend process **(call)**.
- Git: the owner commits and pushes. Tools and agents never commit, push, or create or switch branches.

## 3. Approaches

| | Approach | Gains | Costs |
|---|---|---|---|
| **A (pick)** | A LangGraph graph with a fixed route. Claude does the reading and explaining inside specific steps. | Predictable, testable, cheap; pause and resume are built in. | Less "autonomous"; only two LLM agents in this milestone. |
| B | A Claude supervisor chooses which agent runs next. | Looks more agentic; adapts to new cases. | The route here is known in advance, so it adds cost and failure modes for no gain. |
| C | A plain async pipeline without LangGraph. | Fewest dependencies. | Pause, resume and checkpoints are hand-built, and it drops a skill the project should show. |

A is recommended. A model-driven supervisor earns its place once later modules make the route depend on what is found.

## 4. System architecture

```mermaid
flowchart LR
  UI[Next.js UI] --> API[FastAPI]
  API --> G[LangGraph run]
  G --> EX[Extraction agent]
  G --> CORE[Deterministic core]
  G --> DA[Decision agent]
  EX --> C[Claude API]
  DA --> C
  API --> DB[(PostgreSQL)]
  G --> DB
  API --> FS[(File storage volume)]
```

### Components

| Component | Does | Depends on |
|---|---|---|
| `api` | HTTP, authentication, roles, validation | services |
| `orchestration` | Graph, state, checkpoints, pauses | agents, domain |
| `agents/extraction` | One PDF to raw fields with source quotes | LLM client |
| `agents/decision` | Explains a ranking already computed | LLM client |
| `domain` | Parsing, verification, totals, eligibility, ranking. Pure functions, no I/O | nothing |
| `llm` | The only place that calls Claude; retries, logging, fake for tests | Anthropic SDK |
| `documents` | Upload checks, storage, text and word positions | PyMuPDF |
| `reporting` | Fills a report template. No LLM | database |
| `audit` | Append-only event log | database |

The "Supervisor" from the original plan is the graph itself, and "Quotation Analysis" is the deterministic core. Neither needs a model.

## 5. Agent interaction and LangGraph design

```mermaid
flowchart TD
  S([start]) --> F{one per quote, in parallel}
  F --> E[extract]
  E --> V[parse and verify]
  V --> J[join]
  J --> Q{anything to review?}
  Q -- yes --> R[[pause: human review]]
  R --> K
  Q -- no --> K[check eligibility and rank]
  K --> X[explain]
  X --> A[[pause: approval]]
  A --> P[write report]
  P --> Z([end])
```

```python
class RunState(TypedDict):
    run_id: UUID
    request_id: UUID
    document_ids: list[UUID]
    extractions: Annotated[dict[UUID, ExtractionRef], merge]  # per document
    review_resolved: bool
    ranking_id: UUID | None
    recommendation_id: UUID | None
    approval_id: UUID | None
```

State holds IDs; data lives in the application tables. Checkpoints use LangGraph's PostgreSQL saver with `thread_id = run_id`.

- Agents never call each other. Each returns a typed result to the graph.
- A failed extraction marks that document `failed` and does not stop the others. The user retries it or excludes it, with a reason, during review.
- If no quote is eligible, the run still reaches approval, where the only action is to close it as rejected.
- The graph runs as a background task in the API process. On startup, runs left in `processing` resume from their checkpoint **(call)**. The UI polls run status.

## 6. Extraction and verification

Claude receives one PDF per call, with no tools. For each field it returns the text **as written** and the surrounding quote. It does not return the number used in calculations: code parses that from the written text.

| Step | Done by |
|---|---|
| Find each field, copy its written text, quote and page | Claude |
| Confirm the quote occurs on that page and contains the written text; locate its highlight box | code |
| Parse money, capacity (GB/TB), months (including "three-year"), days (including weeks), "Net 30" | code |
| Cross-check computed total against the quote's stated total | code |

Field statuses: `verified`, `unverified` (quote not found), `unparseable`, `not_found`, `ambiguous` (more than one candidate), `confirmed`, `corrected`. The last two record who, when and why, and keep the original.

A field needs review if it is required and not `verified`, if it affects eligibility, price or score and has a value that is not `verified` (fees, discounts, valid-until, delivery, payment terms included), or if the totals disagree. No unverified value is used or silently dropped. `verified` means the text is really in the document. It does not prove Claude picked the right text, so the approver can open every highlight and the evaluation measures wrong picks.

**Fields:** whether prices include tax, vendor name, quote date, valid-until, currency, offered line items (model, quantity, unit price or price tiers, RAM, storage, warranty), discounts, shipping and other fees (each mandatory or optional), tax, stated total, delivery time, payment terms.

**Required:** vendor name, currency, unit price, RAM, storage, warranty, plus delivery time if the request sets a limit.

## 7. Comparison rules

**Landed total** = unit price for the requested quantity × quantity − unconditional discounts + mandatory fees. Tax is shown but excluded **(call)**. **Effective unit cost** = landed total ÷ quantity. All money is `Decimal`, rounded half-up to 2 places for display only.

**Eligibility** (all must pass): RAM, storage and warranty meet the minimum; effective unit cost is within budget; delivery within the limit if set; currency matches the request; quote not expired on the run date.

**Discounts and fees (call):** code supports a flat amount, a per-unit amount and a percentage of the line subtotal, read from the written text. A fee is mandatory unless a verified quote says it is optional. Conditional discounts (such as early payment) are shown but never applied. A conditional fee, or any other form, goes to review, where the user enters the amount or excludes the quote.

**Flags that send a quote to review.** Every flag can also be resolved by excluding the quote, with a reason.

| Flag | Resolution |
|---|---|
| Several laptop configurations | user picks one |
| Offered quantity differs from requested | user confirms that the unit price and charges apply to the requested quantity |
| Prices only with tax included | user corrects the prices to net, with a reason |
| Totals disagree | user acknowledges (the computed total is used) or corrects a field |

Totals disagree when the stated total differs by more than 1.00 from the computed total at the offered quantity, both with and without tax.

**Score** for eligible quotes, each part from 0 to 1:

| Part | Formula | Default weight **(call)** |
|---|---|---|
| Price | lowest landed total ÷ this total | 0.60 |
| Delivery | fewest days ÷ these days | 0.20 |
| Warranty | these months ÷ most months | 0.10 |
| Payment terms | these net days ÷ most net days | 0.10 |

A missing optional value scores 0 for that part and is shown. A zero or immediate value for delivery counts as 1 day. If no quote states payment terms, that part is 0 for all. Ties go to the lower total, then vendor name. Weights are editable on the request. Each run copies the requirements and weights.

**Explanation.** The decision agent receives the computed facts and writes why the top quote leads, the trade-offs against the others, and the risks. Code checks that every number in the text appears in those facts. On failure it retries once, then shows the ranking without prose. The agent cannot change the ranking.

## 8. Contracts

```python
class SourcedText(BaseModel):
    raw_text: str | None      # exactly as written
    quote: str | None         # surrounding text, verbatim
    page: int | None
    alternatives: list[str]   # other candidates, if ambiguous

class PriceTier(BaseModel):
    min_qty: SourcedText
    unit_price: SourcedText

class LineItem(BaseModel):
    model: SourcedText
    quantity: SourcedText
    unit_price: SourcedText
    price_tiers: list[PriceTier]
    ram: SourcedText
    storage: SourcedText
    warranty: SourcedText

class Charge(BaseModel):
    label: SourcedText
    amount: SourcedText     # flat, per unit or percent, as written
    optional: SourcedText   # text saying the fee is optional, if any
    condition: SourcedText  # text stating a condition, if any

class QuoteExtraction(BaseModel):
    vendor_name: SourcedText
    quote_date: SourcedText
    valid_until: SourcedText
    currency: SourcedText
    prices_include_tax: SourcedText
    line_items: list[LineItem]
    discounts: list[Charge]
    fees: list[Charge]
    tax: SourcedText
    stated_total: SourcedText
    delivery: SourcedText
    payment_terms: SourcedText

class Reason(BaseModel):
    text: str
    document_id: UUID
    field_names: list[str]

class Explanation(BaseModel):
    summary: str
    strengths: list[Reason]
    tradeoffs: list[Reason]
    risks: list[Reason]
```

### Claude usage
- Official `anthropic` Python SDK, structured outputs from these models.
- Model from configuration, default `claude-opus-5-6` for both agents. Effort set explicitly, adaptive thinking.
- Server-side refusal fallback (`fallbacks="default"`) enabled.
- `refusal`, `max_tokens` and `schema_enforcement_failed` are handled as failures; the output is discarded.
- Each call logs model, tokens, latency, prompt version and outcome. Extractions are reused for the same file hash, prompt version and model.

## 9. Data model

```mermaid
erDiagram
  USER ||--o{ PURCHASE_REQUEST : creates
  PURCHASE_REQUEST ||--o{ DOCUMENT : has
  PURCHASE_REQUEST ||--o{ RUN : has
  DOCUMENT ||--o{ EXTRACTION : produces
  EXTRACTION ||--o{ FIELD_VALUE : contains
  RUN ||--o{ RUN_DOCUMENT : uses
  EXTRACTION ||--o{ RUN_DOCUMENT : in
  RUN_DOCUMENT ||--o{ FIELD_REVIEW : records
  RUN ||--o| RANKING : yields
  RANKING ||--o{ QUOTE_RESULT : lists
  RANKING ||--o| RECOMMENDATION : explained_by
  RUN ||--o| APPROVAL : decided_by
  USER ||--o{ APPROVAL : gives
  RUN ||--o{ AUDIT_EVENT : logs
  RUN ||--o{ LLM_CALL : logs
```

`FIELD_VALUE` holds the raw text, parsed value, page, box and status, and is never edited. A review adds a `FIELD_REVIEW` row for that run. A run is never reopened: to try again, start a new run on the same request. `AUDIT_EVENT` is insert-only for the application's database user.

Run statuses: `processing`, `needs_review`, `awaiting_approval`, `approved`, `rejected`, `failed`.

**Request lifecycle (call):** `draft` becomes `open` at the first run and `closed` on approval, which is final. Rejection leaves it `open`. While `open` with no active run, the requester can edit requirements and weights and add documents, for example a revised quote. Each run takes a chosen set of documents. A document used by any run cannot be deleted. Only one run per request can be active (`processing`, `needs_review` or `awaiting_approval`).

## 10. API

All under `/api/v1`, session-cookie authentication.

| Method and path | Role | Purpose |
|---|---|---|
| `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` | any | Session |
| `POST /requests`, `GET /requests`, `GET /requests/{id}`, `PATCH /requests/{id}` | requester | Manage requests (edit while not `closed` and no run is active) |
| `POST /requests/{id}/documents`, `DELETE /documents/{id}` | requester | Upload; remove if no run used it |
| `GET /documents/{id}/file` | both | View the PDF |
| `POST /requests/{id}/runs` | requester | Start processing the chosen documents |
| `GET /runs/{id}` | both | Status, fields, ranking, explanation |
| `POST /runs/{id}/review` | requester | Confirm, correct, acknowledge, pick line item, retry or exclude; then resume |
| `POST /runs/{id}/approval` | approver | `approve` or `reject` with reason |
| `GET /runs/{id}/report` | both | Report |
| `GET /runs/{id}/audit` | both | Event log |

Approvers can also list and read requests. A second approval call returns `409`. So does approving a quote that has expired since the run; the approver rejects and a new run is started **(call)**. Approving a quote other than the top one is allowed if it is eligible and a reason is given **(call)**.

**Screens:** sign in; request list; new request; request detail with upload; run view (progress, review with PDF highlights, comparison table, recommendation, approval); report.

**Report:** an HTML page with a print stylesheet: request, comparison, recommendation, decision, evidence table, audit trail **(call)**.

## 11. Security
- Two seeded roles, `requester` and `approver`; passwords hashed with Argon2; HTTP-only same-site cookies and CSRF protection. A user cannot approve their own request **(call)**.
- Uploads: PDF only, checked by content, at most 10 MB, 20 pages, 10 files per request; stored under generated names. Files with no text layer are rejected with a clear message.
- Prompt injection: document text is treated as data; the extraction call has no tools; eligibility, ranking and approval are outside the model's reach; an injection sample is part of the evaluation.
- Model and document text is rendered as plain text in the UI and report.
- Secrets come from environment variables; `.env` is ignored by git.
- No external commitments: the system sends nothing to vendors.
- Claude Opus 5.6 requires 30-day data retention. Only synthetic data is used in this milestone.

## 12. Temporal

Not used here: the only long wait is for a person, and LangGraph checkpoints cover it. Temporal comes in when work must survive across systems with timers and retries, such as waiting days for RFQ replies, approval reminders and escalation, or ERP calls. It would then own the business process and start LangGraph runs as activities.

## 13. Repository layout **(call)**

```
backend/
  app/{api,orchestration,agents,domain,llm,documents,reporting,audit,db}/
  migrations/
  tests/{unit,integration,workflow}/
  pyproject.toml
frontend/
data/synthetic/        generator, PDFs, ground truth
evaluation/
docs/
docker-compose.yml  Makefile  .env.example  README.md
```

This is flatter than the original plan's `apps/` plus `src/` tree. Folders are added when they have working code.

## 14. Testing and evaluation

| Level | Covers | Uses Claude? |
|---|---|---|
| Unit | parsing, verification, totals, eligibility, ranking, number check | no |
| Integration | API, database, roles, uploads | no (fake client) |
| Workflow | pause, resume, restart, failed document, nothing eligible | no (fake client) |
| End to end | the demo path in a browser | no (fake client) |
| Evaluation | extraction and explanation quality | yes, run by hand |

CI runs everything except evaluation. Domain code is written test-first.

**Synthetic set:** a seeded generator writes PDFs plus expected values and expected ranking. At least 20 quotes across different layouts, including price tiers, fees, a wrong stated total, a missing field, an over-budget offer, an expired quote, several configurations, hidden injection text, and a scanned file that must be rejected.

**Targets (call):** at least 95% field accuracy; zero wrong values marked `verified` on required fields; ranking matches expected on every scenario after review values are applied; injection sample changes nothing. Results, cost and latency are written to a report file. Targets are goals to measure against, not claims.

**Observability:** structured logs with run IDs and the `LLM_CALL` table. OpenTelemetry and Langfuse come later **(call)**.

## 15. Roadmap

1. Foundation: Compose, database, migrations, login and roles, UI shell, CI.
2. Synthetic data generator and domain core.
3. Upload, extraction and verification, with the evaluation harness.
4. Graph, review and approval pauses.
5. Comparison, recommendation and report screens.
6. End-to-end test, README, demo script.

Each step ends with something runnable and tested.

Later milestones: contract terms and supplier risk; invoice three-way matching; RFQ and vendor discovery with Temporal and MCP; observability, deployment and hardening.

## 16. Left to the builder
Library choices not named here, table columns and indexes, prompt wording, component layout and styling, the synthetic generator's internals.
