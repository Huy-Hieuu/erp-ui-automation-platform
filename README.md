<div align="center">

# ERP UI Automation Platform

**An AI operating layer for a legacy web ERP that has no API and no database access.**
<br>
Document AI reads the passports, a rules engine and Claude check the application, and Playwright robots type it into the ERP screens, read every value back and prove it matches.

[![CI](https://github.com/Huy-Hieuu/erp-ui-automation-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/Huy-Hieuu/erp-ui-automation-platform/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![TypeScript](https://img.shields.io/badge/typescript-strict-3178C6?logo=typescript&logoColor=white)
![Playwright](https://img.shields.io/badge/playwright-headless%20chromium-2EAD33?logo=playwright&logoColor=white)
![PostgreSQL 17](https://img.shields.io/badge/postgres-17-4169E1?logo=postgresql&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-black.svg)](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.png">
  <img src="docs/images/overview.png" alt="Registry Desk overview: pipeline, decisions per day, robot runs and recoveries, rule outcomes and OCR confidence" width="900">
</picture>

</div>

## What this is

Many back offices run on a web ERP that nobody is allowed to change.
There is no API, no database access and no vendor roadmap, only screens.
This project shows how to put a reliable, auditable automation layer on top of such a system, using company formation as the first process:

1. A customer applies through a **portal** and uploads passport scans.
2. **Document AI** reads each passport (Tesseract offline, or Azure AI Document Intelligence), parses the MRZ, validates check digits and scores every field.
3. A deterministic **rules engine** checks company names (reserved and prohibited words, similarity to registered names, Arabic transliteration), activities, capital and shareholders.
4. **Claude** (structured output, schema-validated) writes advisory decision support for the registrar.
5. **Playwright robots** enter the application into the ERP screen by screen, save, read every field back and confirm it matches.
6. A registrar approves or rejects in the **review workspace**, and a robot writes the decision back into the ERP.

An overview dashboard tracks throughput, rule outcomes and OCR confidence, and a live operations view shows what each robot is doing, step by step, with its latest masked screen.
Everything runs locally with one command, against a deliberately hostile mock ERP.
No cloud account or API key is needed.

<table>
  <tr>
    <td width="50%"><img src="docs/images/robot-run.gif" alt="A robot entering an application into the legacy ERP"><br><sub><b>A robot at work:</b> search by idempotency key, create, add shareholders, read back, verify.</sub></td>
    <td width="50%"><img src="docs/images/legacy-erp.png" alt="The legacy ERP the robots drive"><br><sub><b>The target:</b> CorpReg 4.2, a server-rendered legacy ERP with expiring sessions and generated element ids.</sub></td>
  </tr>
</table>

## Architecture

```mermaid
flowchart LR
    subgraph users[" "]
        customer(["Customer"])
        registrar(["Registrar"])
    end

    subgraph web["web/ (React + TypeScript + Vite)"]
        portal["Customer portal"]
        workspace["Review workspace"]
    end

    subgraph platform["Platform"]
        api["api/<br/>FastAPI"]
        docai["docai/<br/>Tesseract · Azure DI<br/>MRZ + check digits"]
        rules["api/rules/<br/>names · activities<br/>shareholders · documents"]
        llm["llm/<br/>Claude · Azure Foundry · fake<br/>structured output"]
        pg[("PostgreSQL 17<br/>applications · write queue<br/>checkpoints · audit log")]
        robots["robots/<br/>worker pool<br/>1 browser context per worker"]
    end

    erp[["Legacy web ERP<br/>(screens only)"]]

    customer --> portal --> api
    registrar --> workspace --> api
    api --> docai
    api --> rules
    api --> llm
    api -- "one transaction:<br/>state + audit + job" --> pg
    robots -- "claim job<br/>FOR UPDATE SKIP LOCKED" --> pg
    robots -- "headless Chromium<br/>label/role selectors" --> erp
```

The API never talks to the ERP.
Every ERP write is a row in a Postgres-backed **write queue**, created in the same transaction as the state change and its audit events.
Robots are the only writers, and they report back through checkpoints, step traces and audit events.

### One application, end to end

```mermaid
sequenceDiagram
    autonumber
    actor C as Customer
    participant API as API
    participant DOC as Document AI
    participant LLM as Claude
    participant DB as Postgres
    participant R as Robot
    participant ERP as Legacy ERP
    actor REG as Registrar

    C->>API: upload passport
    API->>DOC: OCR + MRZ parse
    DOC-->>API: fields, confidence per field, check digits
    C->>API: submit application (Idempotency-Key)
    API->>API: rules engine
    API->>LLM: minimised facts (no names, no passport numbers)
    LLM-->>API: DecisionSupport (pydantic-validated)
    API->>DB: application + audit + job "register:APP-…" (one transaction)
    R->>DB: claim job (SKIP LOCKED)
    R->>ERP: search by External Reference
    alt record already exists
        ERP-->>R: 1 match, reuse it
    else not found
        R->>ERP: fill form by label, Save
        Note over R,ERP: timeout or expired session means "unknown",<br/>so the robot looks again before writing again
    end
    loop each shareholder
        R->>ERP: add if missing (look, act, look)
    end
    R->>ERP: read every field back
    R->>DB: verified, status in_review, checkpoint, audit
    REG->>API: approve / reject
    API->>DB: decision + audit + job "decision:APP-…"
    R->>ERP: set status + remarks, read back
    R->>DB: approved / rejected
```

## Why the hard parts are hard

<table>
<tr><th width="22%">Problem</th><th>What goes wrong in practice</th><th>How this repo handles it</th></tr>
<tr>
<td><b>Idempotent UI writes</b></td>
<td>A screen has no idempotency key. The ERP can commit a record and then answer after the robot has given up. A naive retry creates a duplicate company.</td>
<td>Every flow is a resumable state machine built on one primitive, <code>ensure</code>: <b>look, act only if missing, and after any ambiguous outcome look again</b> (<a href="robots/flows.py">robots/flows.py</a>). The portal reference is typed into the ERP's <i>External Reference</i> field and used as the lookup key. Checkpoints in Postgres let a retry resume after the last proven step. More than one match stops the job for a human instead of guessing.</td>
</tr>
<tr>
<td><b>Session expiry</b></td>
<td>Idle sessions expire mid-flow, the POST is silently dropped and the ERP shows a login page. Form tokens are single-use, so the old form cannot simply be resubmitted.</td>
<td>The ERP client detects the login screen on every navigation, signs in again and returns to the page (<a href="robots/erp.py">robots/erp.py</a>). A dropped POST is treated as <i>unknown</i>, not as failed, so <code>ensure</code> looks before writing again. Every re-login is recorded in the step trace.</td>
</tr>
<tr>
<td><b>Selector stability</b></td>
<td>Element ids are regenerated on every render. Columns move. Labels are the only stable contract.</td>
<td>One module knows the screens (<a href="robots/screens.py">robots/screens.py</a>). It finds inputs by visible label and buttons by role and name, and reads tables by header text. When the ERP changes, that file is the only one to edit.</td>
</tr>
<tr>
<td><b>Verification</b></td>
<td>The ERP reformats what it stores (money separators, <code>DD/MM/YYYY</code> dates, codes shown as names). A "saved" banner proves nothing about the values.</td>
<td>After saving, the robot reads every field back and compares normalised values (<a href="robots/mapping.py">robots/mapping.py</a>). A mismatch triggers one correction; a second mismatch stops the job with a precise reason.</td>
</tr>
<tr>
<td><b>Parallelism</b></td>
<td>Many robots share one queue. Two workers must never take the same job, and a crashed worker must not strand its job.</td>
<td>Workers claim with <code>FOR UPDATE SKIP LOCKED</code> and hold a lease. A reaper requeues expired leases. Retryable errors back off exponentially; validation errors stop immediately (<a href="core/queue.py">core/queue.py</a>). One headless Chromium hosts N isolated browser contexts, one ERP session each (<a href="robots/worker.py">robots/worker.py</a>).</td>
</tr>
<tr>
<td><b>PII</b></td>
<td>Passport data ends up in logs, error messages, screenshots, LLM prompts and test fixtures.</td>
<td>A logging filter redacts MRZ lines, passport numbers, e-mails, dates and PII-named fields from every record (<a href="core/logging.py">core/logging.py</a>). Robot screenshots, both the failure shots and the live frames on the operations page, mask every form field and data-table cell before they leave the browser. The LLM gets ages and nationalities, never names or document numbers (<a href="llm/schema.py">llm/schema.py</a>). Audit details hold references and outcomes only. All sample passports are generated, for fictional states.</td>
</tr>
</table>

## Screenshots

| Robot operations | Customer portal |
| --- | --- |
| <img src="docs/images/robot-operations.png" alt="Four robots at work, each with its progress through search, create, read back, shareholders and verify, recent steps and latest screen"> | <img src="docs/images/customer-portal.png" alt="Customer portal shareholders step with the passport read by OCR, MRZ check digits and per-field confidence"> |
| Each worker's current job, its progress through the flow, re-logins and retries as they happen, and the latest masked ERP screen. A timeline below shows every step of the last twelve minutes. | A four-step application. A passport photo, or one of the sample passports, fills in the shareholder, and every field shows where it came from and how sure the OCR is. |

| Application detail | Review queue |
| --- | --- |
| <img src="docs/images/application-detail.png" alt="Application detail with lifecycle, rule checks and the registrar decision panel"> | <img src="docs/images/review-queue-dark.png" alt="Review queue in dark mode"> |
| Where the application is in its life, rule results, the passport evidence next to the form values, advisory AI suggestion, robot runs and audit trail. [Full page](docs/images/application-detail-full.png), [dark mode](docs/images/application-detail-dark.png). | Status filters, rule check summary, lowest OCR confidence and the AI suggestion for every application. Light and dark themes follow the system setting. |

## Quickstart

Requirements: Docker with Compose.

```bash
git clone https://github.com/Huy-Hieuu/erp-ui-automation-platform.git
cd erp-ui-automation-platform
make demo
```

`make demo` builds and starts the stack and back-fills two weeks of synthetic history for the dashboards.
Then it submits seven sample applications through the API, waits while the robots enter them into the ERP, approves two, rejects one and waits for the write-back.
The mock ERP runs with chaos switched on (random busy errors, slow commits and dropped sessions), so the robot timelines show real retries and re-logins.

| Service | URL |
| --- | --- |
| Review workspace, and the customer portal at `/portal` | http://localhost:8080 |
| API (OpenAPI docs) | http://localhost:8000/docs |
| Legacy ERP (`clerk` / `clerk-demo-password`) | http://localhost:8100 |

Other targets: `make logs`, `make down`, `make test`, `make lint`.
Switch decision support to Claude with `LLM_PROVIDER=anthropic ANTHROPIC_API_KEY=... make up`.
Switch document reading to Azure by setting `AZURE_DI_ENDPOINT` and `AZURE_DI_KEY`.

### Local development

```bash
make install            # uv sync, Chromium headless shell, npm ci
make db                 # PostgreSQL 17 on localhost:5433
uv run pytest           # Python tests (Tesseract needed for the OCR tests)
cd web && npm run dev   # Vite on :5173, proxies /api to :8000
```

## Project layout

```text
.
├── api/              FastAPI service: intake, decisions, read models, job retry
│   └── rules/        rules engine: names (+ Arabic normalisation), activities, capital, shareholders, documents
├── core/             settings, Postgres pool, migrations runner, write queue, audit log, PII-safe logging
├── db/migrations/    plain SQL migrations (append-only audit table enforced by trigger)
├── docai/            passport reading: Tesseract path, Azure Document Intelligence adapter, MRZ parser
│   └── samples/      generator + synthetic passport images for fictional states
├── llm/              decision-support schema and providers: Anthropic, Azure Foundry, deterministic fake
├── mock-erp/         CorpReg 4.2, the hostile legacy ERP used as robot target (FastAPI + Jinja)
├── robots/           Playwright robots: selector layer, ERP client, idempotent flows, worker pool
├── web/              React + TypeScript + Vite: overview, review workspace, robot operations, customer portal
├── scripts/          end-to-end demo, synthetic history, README screenshot capture
├── tests/            pytest: rules, MRZ/OCR, LLM, queue, API, robots under injected faults
├── infra/            Bicep for Azure Container Apps, Key Vault, PostgreSQL Flexible Server
├── .github/workflows CI (lint, tests, images, Bicep) and a manual-only deploy
├── Dockerfile        api, robots and mock-erp targets
└── docker-compose.yml
```

## Testing

```bash
make test
```

The robot tests drive headless Chromium against the mock ERP with faults injected at exact moments, and assert the same invariant every time: **one application, exactly one ERP record, and the read-back matches**.

| Scenario | What is injected | What must hold |
| --- | --- | --- |
| Happy path | nothing | record created, 3 shareholders, every field verified |
| Commit then timeout | ERP saves, then answers after the robot timeout | no duplicate: the robot finds the saved record |
| Session expiry mid-flow | session dropped on the next 3 POSTs | robot re-logs in, record complete, re-login traced |
| Busy ERP | 4 consecutive "system busy" pages | retried with backoff, one record |
| Crash after save | checkpoint deleted, job requeued | rerun reuses the existing record |
| Parallel under chaos | 8 jobs, 4 workers, random busy/slow/expired | 8 records, no duplicates, work spread across workers |
| ERP validation error | name the ERP rejects | job fails once, no retry, masked screenshot kept |
| Decision write-back | slow commit on status change | status written once and verified |

Other suites cover MRZ check digits and OCR-confusion repair, Tesseract accuracy on every sample image, the Azure adapter (mocked HTTP with polling), every rule family, Arabic normalisation and transliteration, structured-output parsing, concurrent `SKIP LOCKED` claims, backoff and leases, the append-only audit table, API idempotency and PII redaction.
The web app has Vitest tests for the confidence bar, rule grouping, the decision panel, portal step validation, chart axes, robot progress and formatting.

CI runs Ruff, pytest (with PostgreSQL 17, Tesseract and Chromium), the web lint, typecheck, tests and build, a Docker build of every image, and a Bicep build and lint.

## Deployment

`infra/` deploys the platform to **Azure Container Apps**: api and web apps, a robot worker app that scales on queue depth with a KEDA PostgreSQL rule, Azure Database for PostgreSQL Flexible Server 17, Key Vault for every secret (referenced by name, never stored in the repo), a container registry and a managed identity.
The [deploy workflow](.github/workflows/deploy.yml) is `workflow_dispatch` only and signs in to Azure with OIDC.
See [infra/README.md](infra/README.md) for the two-step first deployment.

## Design decisions

| Decision | Why | Trade-off |
| --- | --- | --- |
| Robots are the only ERP writers, via a Postgres write queue | One place for retries, ordering, audit and back-pressure; the API stays fast and never blocks on the ERP | Writes are asynchronous, so the UI shows queue states |
| Look-act-look instead of "retry on error" | A UI write cannot be made atomic; only re-reading the ERP tells the truth after a timeout | Extra searches and reads per write (about one second each) |
| Portal reference stored in an ERP field as the idempotency key | The only durable link between our record and the ERP record | Needs one free-text field on the ERP form |
| Labels and roles as selectors, in one module | Ids are generated, labels are what users rely on too | Label renames still need a one-line change |
| `SKIP LOCKED` queue in Postgres, not a broker | Same database as the state it changes, transactional enqueue, no extra service | Polling with jitter instead of push |
| Browser contexts, not browsers, per worker | Isolated cookies and sessions at a fraction of the memory | A Chromium crash takes down the whole pool of that container; the orchestrator restarts it and leases hand the jobs back |
| Rules decide, the LLM advises | Deterministic, testable outcomes; the model explains and asks good questions | A real model is needed for nuance such as translated (not transliterated) Arabic names |
| Minimised LLM input | No personal data leaves the platform | The model cannot reason about names of people |
| Plain SQL migrations | Readable, reviewable, no ORM in the way | No auto-generated migrations |
| Tesseract offline, Azure DI by environment | Demo and tests run without keys; production gets better accuracy | Two adapters behind one interface |

## License

[MIT](LICENSE).
All data in this repository is synthetic.
