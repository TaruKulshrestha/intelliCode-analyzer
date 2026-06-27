import * as cp from "child_process";
import * as path from "path";
import * as vscode from "vscode";

const SUPPORTED = new Set([
  ".py",
  ".js",
  ".ts",
  ".java",
  ".go",
  ".cs",
  ".c",
  ".cpp",
  ".cc",
  ".cxx",
]);

const SEVERITY_RANK: Record<string, number> = { low: 1, medium: 2, high: 3 };

interface BugIssue {
  line: number;
  severity: string;
  category: string;
  message: string;
  suggestion?: string;
}

interface AnalysisResult {
  code_health_score: number;
  total_issues: number;
  bugs: BugIssue[];
  security_issues: BugIssue[];
  optimizations: BugIssue[];
}

const collection = vscode.languages.createDiagnosticCollection("intellicode");

function getConfig() {
  return vscode.workspace.getConfiguration("intellicode");
}

function backendDir(): string | undefined {
  const folder = vscode.workspace.workspaceFolders?.[0];
  if (!folder) {
    return undefined;
  }
  const rel = getConfig().get<string>("backendPath", "backend");
  return path.join(folder.uri.fsPath, rel);
}

function runCli(args: string[]): Promise<string> {
  return new Promise((resolve, reject) => {
    const backend = backendDir();
    if (!backend) {
      reject(new Error("No workspace folder open"));
      return;
    }

    const python = getConfig().get<string>("pythonPath", "python");
    const env = { ...process.env, PYTHONPATH: backend };
    const proc = cp.spawn(python, ["-m", "app.cli", ...args], {
      cwd: backend,
      env,
    });

    let stdout = "";
    let stderr = "";
    proc.stdout.on("data", (chunk) => (stdout += chunk));
    proc.stderr.on("data", (chunk) => (stderr += chunk));
    proc.on("close", (code) => {
      if (code !== 0 && !stdout) {
        reject(new Error(stderr || `CLI exited with code ${code}`));
      } else {
        resolve(stdout);
      }
    });
  });
}

function severityToDiagnostic(sev: string): vscode.DiagnosticSeverity {
  if (sev === "high") {
    return vscode.DiagnosticSeverity.Error;
  }
  if (sev === "medium") {
    return vscode.DiagnosticSeverity.Warning;
  }
  return vscode.DiagnosticSeverity.Information;
}

function issuesToDiagnostics(
  doc: vscode.TextDocument,
  result: AnalysisResult,
  minSeverity: string
): vscode.Diagnostic[] {
  const minRank = SEVERITY_RANK[minSeverity] ?? 1;
  const diagnostics: vscode.Diagnostic[] = [];

  const buckets: Array<[string, BugIssue[]]> = [
    ["Security", result.security_issues],
    ["Bug", result.bugs],
    ["Optimization", result.optimizations],
  ];

  for (const [label, issues] of buckets) {
    for (const issue of issues) {
      if ((SEVERITY_RANK[issue.severity] ?? 1) < minRank) {
        continue;
      }
      const line = Math.max(0, (issue.line || 1) - 1);
      const range = doc.lineAt(Math.min(line, doc.lineCount - 1)).range;
      const diag = new vscode.Diagnostic(
        range,
        `[${label}] ${issue.message}`,
        severityToDiagnostic(issue.severity)
      );
      diag.source = "IntelliCode";
      if (issue.suggestion) {
        diag.code = issue.suggestion.slice(0, 120);
      }
      diagnostics.push(diag);
    }
  }

  return diagnostics;
}

async function analyzeDocument(doc: vscode.TextDocument) {
  const ext = path.extname(doc.fileName).toLowerCase();
  if (!SUPPORTED.has(ext)) {
    return;
  }

  try {
    const output = await runCli(["file", doc.fileName, "--format", "json"]);
    const result = JSON.parse(output) as AnalysisResult;
    const minSeverity = getConfig().get<string>("minSeverity", "low");
    collection.set(doc.uri, issuesToDiagnostics(doc, result, minSeverity));

    vscode.window.setStatusBarMessage(
      `IntelliCode: Health ${result.code_health_score.toFixed(0)} · ${result.total_issues} issues`,
      4000
    );
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    vscode.window.showWarningMessage(`IntelliCode: ${message}`);
  }
}

export function activate(context: vscode.ExtensionContext) {
  const analyze = (doc?: vscode.TextDocument) => {
    const target = doc ?? vscode.window.activeTextEditor?.document;
    if (target) {
      analyzeDocument(target);
    }
  };

  context.subscriptions.push(
    collection,
    vscode.commands.registerCommand("intellicode.analyzeFile", () => analyze()),
    vscode.commands.registerCommand("intellicode.analyzeWorkspace", async () => {
      try {
        const output = await runCli(["scan", ".", "--format", "summary"]);
        vscode.window.showInformationMessage(output.replace(/\n/g, " · "));
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        vscode.window.showErrorMessage(`IntelliCode: ${message}`);
      }
    }),
    vscode.workspace.onDidSaveTextDocument((doc) => {
      if (getConfig().get<boolean>("analyzeOnSave", true)) {
        analyze(doc);
      }
    })
  );

  if (vscode.window.activeTextEditor) {
    analyze(vscode.window.activeTextEditor.document);
  }
}

export function deactivate() {
  collection.clear();
  collection.dispose();
}
