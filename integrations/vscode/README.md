# IntelliCode Analyzer — VS Code Extension

Analyze the current file on save and show inline squiggles for bugs, security issues, and optimizations.

## Setup

1. Install backend dependencies (from repo root):

   ```bash
   cd backend && pip install -r requirements.txt
   cd app/services/engines && npm ci
   ```

2. Open this repository (or any project with `backend/` on the path) in VS Code.

3. Run **Extensions: Install from Folder** and select `integrations/vscode`, or press F5 to launch the Extension Development Host.

## Commands

- **IntelliCode: Analyze Current File** — refresh diagnostics for the active editor
- **IntelliCode: Analyze Workspace** — print aggregate health score in a notification

## Settings

| Setting | Default | Description |
|---------|---------|-------------|
| `intellicode.pythonPath` | `python` | Python executable |
| `intellicode.backendPath` | `backend` | Backend folder relative to workspace root |
| `intellicode.analyzeOnSave` | `true` | Analyze when a supported file is saved |
| `intellicode.minSeverity` | `low` | Filter diagnostics (`low`, `medium`, `high`) |

## Build

```bash
cd integrations/vscode
npm install
npm run compile
```
