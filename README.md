# ProcureMind

Compare vendor quotations with evidence you can check, and keep the purchasing decision with a person.

Upload quotation PDFs for a purchase request. Claude reads each one, code verifies what it read against the document, code ranks the offers, and an approver approves or rejects. Every value used in the decision links back to its place in the PDF, or to the person who entered it.

All data here is synthetic.

## How it works

```mermaid
flowchart LR
  P[Quote PDFs] --> E[Extraction agent<br/>Claude]
  E --> V[Verify and parse<br/>code]
  V --> H{Needs review?}
  H -- yes --> R[Requester resolves]
  H -- no --> C[Totals, eligibility, ranking<br/>code]
  R --> C
  C --> X[Explanation agent<br/>Claude]
  X --> A[Approver decides]
  A --> D[Report and audit log]
```

- **The model never supplies a number used in a calculation.** It returns the text as written plus the surrounding quote. Code confirms the quote is on that page and parses the value.
- **The model cannot change the ranking.** It only explains it, and its explanation is dropped if it contains a number that is not in the computed facts.
- **A person can overrule the reading.** Flagged values stop the run. A requester can also ask to check every value before ranking, because a value can be in the document and still be the wrong one. Changes keep who, why and the original.
- **Pauses survive restarts.** The run is a LangGraph graph checkpointed in PostgreSQL.

Stack: FastAPI, LangGraph, SQLAlchemy, PostgreSQL, PyMuPDF, the Anthropic SDK, Next.js, Tailwind CSS.

Design: [docs/superpowers/specs](docs/superpowers/specs/2026-12-25-procuremind-quotes-to-approval-design.md). Walkthrough: [docs/demo-script.md](docs/demo-script.md).

## Run it

You need Docker.

```bash
make up     # builds and starts database, API and UI; creates .env on first run
make seed   # creates requester@example.com and approver@example.com
```

Open http://localhost:3010. The passwords are `SEED_REQUESTER_PASSWORD` and `SEED_APPROVER_PASSWORD` in `.env`. Change them and `SESSION_SECRET` before using this anywhere but your own machine.

By default `LLM_MODE=fake`: no credentials are needed, and only the PDFs in `data/synthetic/quotes/` can be read.

### With Claude

Set `LLM_MODE=anthropic` in `.env`. Claude Opus 5.6 is the default model and requires 30-day data retention on your Anthropic organization.

In Docker, also set `ANTHROPIC_API_KEY` in `.env`, then run `make up` again.

Outside Docker (needs [uv](https://docs.astral.sh/uv/), Node 24 and pnpm):

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
make migrate
cd backend && uv run uvicorn app.asgi:app --port 8010
cd frontend && pnpm install && pnpm dev          # in a second terminal
```

`.env` is not exported to your shell, so here an API key must be set with `export`.

## Test

```bash
make test   # backend tests (PostgreSQL in Docker), frontend unit tests and type check
make lint
make e2e    # browser test of the whole flow; needs Google Chrome
make eval   # measures extraction and explanations with Claude; costs money, asks first
```

Tests and CI use a fake model, so they show that the system handles model output correctly, not how accurate Claude is. That is what `make eval` measures. **No evaluation results are recorded yet.**

## Not built

Quotes and requests in currencies other than USD, EUR and GBP. Vendor discovery, RFQs and email, contract analysis, supplier risk, invoice matching, ERP integration, MCP servers, OCR for scanned PDFs, currency conversion, multiple tenants and cloud deployment.

## Licence note

PDF handling uses [PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright), which is offered under the AGPL or a commercial licence. Check that this fits before distributing or hosting the project.
