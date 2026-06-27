# IntelliCode Analyzer

Paste code, upload a file, and get a quick read on what's wrong with it — bugs, security holes, performance nits, and complexity red flags. Results land in a dark-themed React dashboard with a health score, issue breakdown, and suggestions you can preview or apply right in the editor.

Every analysis is saved to MongoDB so you can revisit past runs on the History page, filter by file or language, and see how your health score has moved over time.

## What it does

**Languages:** Python, JavaScript, TypeScript, Java, Go, C#, and C/C++.

**Findings** are grouped into three buckets: bugs, security issues, and optimizations. Each issue includes a line number, severity, and a suggestion you can copy, preview as a diff, or apply directly in CodeMirror.

**Complexity metrics** cover cyclomatic complexity, maintainability index, estimated time complexity, and Halstead metrics when available.

**Code health score** is a 0–100 rollup based on issue severity, maintainability, and complexity. It shows up on the analysis view and is stored with every run.

**Project analysis** (`/projects`) accepts a zip upload or public GitHub URL, walks every supported source file (skipping `node_modules`, `.git`, build dirs, etc.), and produces a per-project dashboard with:
- Aggregate health score across all analyzed files
- Language breakdown (file counts and per-language scores)
- Worst files ranked by health score
- Cross-file issue groups — e.g. "Hardcoded credentials in 4 files"

**History** (`/history`) lists past analyses from MongoDB. You can search by filename, filter by language, reopen any result in the editor, and spot trends via:
- A multi-line chart — health score over time, one line per file
- Per-entry sparklines — recent score movement for that file

**AI layer** (optional): static rules find issues; AI explains and proposes fixes. After each scan you get a risk brief, per-issue explanations (with a “junior mode” toggle), and AI-generated patches that are **re-checked by the same static engines** before you apply them. Compare two history runs to see what got worse.

Pluggable LLM providers — pick what fits your privacy model:

| Provider | Config |
|----------|--------|
| **Anthropic** (default) | `ANTHROPIC_API_KEY`, optional `ANTHROPIC_MODEL` |
| **OpenAI** | `LLM_PROVIDER=openai`, `OPENAI_API_KEY`, optional `OPENAI_MODEL` |
| **Ollama (local)** | `LLM_PROVIDER=ollama`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL` |

## Stack

| Layer    | Tools |
|----------|-------|
| Frontend | React, Vite, Tailwind, CodeMirror, Recharts |
| Backend  | FastAPI, Pydantic |
| Database | MongoDB |

```
frontend/          → React UI (dashboard, history, editor)
backend/app/       → FastAPI app (entry: app.main:app)
  routes/          → /api/analyze, /api/history, etc.
  services/        → static analyzer + LLM assist (summary, explain, patch)
  models/          → request/response schemas
  core/            → auth, config
```

## Getting started

### Backend

```bash
cd backend
python -m venv .venv
```

Activate the venv:

```powershell
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

Create `backend/.env`:

```env
MONGO_URL=<your-mongodb-connection-string>
DB_NAME=<your-database-name>
CORS_ORIGINS=*
API_KEY=<your-secret-api-key>
ANTHROPIC_API_KEY=<your-anthropic-api-key>
# Optional AI provider settings:
# LLM_PROVIDER=anthropic|openai|ollama
# OPENAI_API_KEY=
# OLLAMA_BASE_URL=http://localhost:11434
# OLLAMA_MODEL=llama3.2
```

`API_KEY` guards all `/api/*` routes. Send it as `X-API-Key` on every request. If you leave it unset, the API runs open — fine for local dev, not for anything public.

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- API: http://localhost:8000/api  
- Docs: http://localhost:8000/docs

### Frontend

From the project root:

```bash
npm install   # or: yarn install
```

Create `.env` in the project root:

```env
VITE_BACKEND_URL=http://localhost:8000
VITE_API_KEY=<same value as backend API_KEY>
```

```bash
npm run dev   # or: yarn dev
```

App runs at http://localhost:3000.

### Docker Compose

If you'd rather not wire up MongoDB yourself:

```bash
docker compose up --build
```

| Service  | URL |
|----------|-----|
| Frontend | http://localhost:3000 |
| Backend  | http://localhost:8000/api |
| Docs     | http://localhost:8000/docs |
| MongoDB  | mongodb://localhost:27017 |

Set `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, or `LLM_PROVIDER=ollama` before starting if you want AI features.

## API quick reference

`POST /api/analyze` — analyze code from the request body.

`POST /api/analyze/file` — upload a file.

`POST /api/analyze/summary` — SSE stream for the AI risk brief.

`POST /api/analyze/explain` — SSE stream explaining one flagged issue (`junior_mode: true` for simpler language).

`POST /api/analyze/patch` — AI-generated patch for one issue + static re-check metrics.

`POST /api/analyze/compare` — diff two analysis results (new/resolved/worsened issues, health delta).

`POST /api/analyze/compare/summary` — SSE “what got worse?” narrative for a comparison.

`GET /api/analyze/llm/providers` — list configured LLM providers.

`GET /api/history` — paginated analysis history (20 per page).

`GET /api/history/{id}` — single analysis by ID.

`POST /api/projects/analyze/zip` — upload a `.zip` archive; analyzes up to 300 supported files.

`POST /api/projects/analyze/github` — body `{ "url": "https://github.com/owner/repo" }`; fetches public repo zipball.

`GET /api/projects` — paginated project scan history.

`GET /api/projects/{id}` — full project dashboard with file results and issue groups.

Example analyze response:

```json
{
  "id": "…",
  "filename": "example.py",
  "language": "python",
  "code_snippet": "…",
  "bugs": [],
  "security_issues": [],
  "optimizations": [],
  "complexity": {
    "cyclomatic_complexity": 4,
    "maintainability_index": 72,
    "estimated_time_complexity": "O(n)",
    "halstead_metrics": {}
  },
  "code_health_score": 78.5,
  "ai_summary": null,
  "total_issues": 0,
  "timestamp": "2026-06-08T12:00:00Z"
}
```

## Scripts

**Frontend:** `npm run dev` · `npm run build` · `npm run preview`

**Backend:** `uvicorn app.main:app --reload`

**CLI (no MongoDB):** from `backend/` with `PYTHONPATH=.`:

```bash
python -m app.cli scan . --format summary          # Health: 71 · Files · Issues
python -m app.cli scan . --format sarif -o results.sarif
python -m app.cli file path/to/file.py --format json
pip install -e .   # from repo root — installs intellicode command
```

## CI/CD and developer workflow integrations

Competitors differentiate on *where* analysis runs, not just the dashboard. IntelliCode ships four integration surfaces:

| Integration | Value |
|-------------|-------|
| **GitHub Action** | Analyze on every PR; comment with health score delta vs base |
| **SARIF export** | Upload to GitHub Advanced Security or Azure DevOps code scanning |
| **Pre-commit hook** | Fast local scan of staged files before commit |
| **VS Code extension** | Analyze current file on save; inline squiggles |

### GitHub Action

Add to `.github/workflows/intellicode.yml`:

```yaml
name: IntelliCode
on:
  pull_request:

permissions:
  contents: read
  pull-requests: write

jobs:
  analyze:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: ./action   # or your-org/intelliCode-analyzer/action@main
        with:
          base-ref: main
          post-comment: "true"
          # upload-sarif: "true"   # needs security-events: write
          # fail-under: "70"
```

On each PR the action posts a comment like **Health: 71 (−4 vs main)** with a breakdown table and worst files. Outputs `health-score`, `health-delta`, and `total-issues` for downstream steps.

### SARIF export

```bash
python -m app.cli scan . --format sarif -o intellicode.sarif
```

Use with `github/codeql-action/upload-sarif` or Azure DevOps `PublishBuildArtifacts` + SARIF ingestion. Enable `upload-sarif: true` on the GitHub Action to push results to the Security tab automatically.

### Pre-commit hook

**This repo (local hook):**

```bash
pip install pre-commit
pre-commit install
```

**Other repos** — add to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/your-org/intelliCode-analyzer
    rev: main
    hooks:
      - id: intellicode-analyze
```

Scans only staged `.py`, `.js`, `.ts`, `.java`, `.go`, `.cs`, and C/C++ files. Fails the commit when issues are found (`--fail-on-issues`).

### VS Code extension

See [`integrations/vscode/README.md`](integrations/vscode/README.md). Open the folder in VS Code, install from `integrations/vscode`, and get diagnostics on save with configurable minimum severity.

## When things break

- **Frontend can't reach the backend** — double-check `VITE_BACKEND_URL` and that uvicorn is on port 8000.
- **Backend won't start** — `MONGO_URL` and `DB_NAME` need to be set in `backend/.env`.
- **401 on API calls** — make sure `VITE_API_KEY` matches `API_KEY` in the backend.
- **No AI features** — set `LLM_PROVIDER=ollama` and run Ollama locally, or add `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`.
- **Empty history chart** — run a few analyses on the same file; the trend needs at least one data point per filename.
