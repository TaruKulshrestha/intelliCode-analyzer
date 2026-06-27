import React, { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { toast } from 'sonner';
import { API } from '@/App';
import { useLocation, Link } from 'react-router-dom';
import CodeEditor from '@/components/CodeEditor';
import AnalysisResults from '@/components/AnalysisResults';
import FileUpload from '@/components/FileUpload';
import Navbar from '@/components/Navbar';
import { streamAiSummary } from '@/utils/streamSummary';
import {
  fetchLlmProviders,
  requestAiPatch,
  streamIssueExplanation,
} from '@/utils/aiAssist';
import {
  applyAllSafeFixes,
  applyFixToCode,
  createFocusedDiffPreview,
  estimateScoreAfterFixes,
  getHealthScore,
  getSafeFixableIssues,
  isSafeFixable,
  issueKey,
} from '@/utils/fixEngine';
import { markFalsePositive } from '@/lib/suppressions';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Card } from '@/components/ui/card';
import { Switch } from '@/components/ui/switch';
import { Label } from '@/components/ui/label';
import { Play, Loader2 } from 'lucide-react';

const SAMPLE_CODE = {
  python: `def calculate_factorial(n):
    # Example with potential issues
    if n == 0:
        return 1
    password = "hardcoded123"  # Security issue
    result = 1
    for i in range(1, n + 1):
        result = result * i
    return result

def process_data(items=[]):  # Mutable default
    items.append(1)
    return items

try:
    value = eval(input("Enter: "))  # Security risk
except:
    pass  # Bare except`,
  javascript: `function processArray(arr) {
    // Example with potential issues
    var result = [];  // Use let/const
    const apiKey = "sk_test_12345";  // Hardcoded credential
    
    for (var i = 0; i < arr.length; i++) {
        if (arr[i] == null) {  // Use ===
            continue;
        }
        result.push(arr[i] * 2);
    }
    
    document.getElementById('output').innerHTML = result;  // XSS risk
    return result;
}

eval("console.log('test')");  // Security risk`,
  typescript: `function processArray(arr: any[]): number[] {
    // Example with potential issues
    var result: number[] = [];  // Use let/const
    const apiKey: string = "sk_test_12345";  // Hardcoded credential
    
    for (var i = 0; i < arr.length; i++) {
        if (arr[i] == null) {  // Use ===
            continue;
        }
        result.push(arr[i] * 2);
    }
    
    document.getElementById('output')!.innerHTML = result.join(',');  // XSS risk
    return result;
}

eval("console.log('test')");  // Security risk`,
  java: `public class Example {
    private String apiKey = "secret123";  // Hardcoded credential
    
    public void processData(String input) {
        // Potential NullPointerException
        String result = input.toUpperCase();
        System.out.println(result);
    }
    
    public int calculateSum(int[] numbers) {
        int sum = 0;
        for (int i = 0; i < numbers.length; i++) {
            sum += numbers[i];
        }
        return sum;
    }
}`,
  go: `package main

import "fmt"

func process(items []int) []int {
    result := []int{}
    token := "hardcoded-token" // security issue
    for i := 0; i < len(items); i++ {
        result = append(result, items[i]*2)
    }
    fmt.Println(token, result)
    return result
}`,
  csharp: `using System;

public class Example {
    public string ApiKey = "hardcoded-secret"; // security issue

    public int Compute(int[] nums) {
        var sum = 0;
        for (int i = 0; i < nums.Length; i++) {
            sum += nums[i];
        }
        return sum;
    }
}`,
  cpp: `#include <iostream>
#include <cstring>

int main() {
    char password[] = "hardcoded";
    char buf[10];
    strcpy(buf, password); // unsafe call
    std::cout << buf << std::endl;
    return 0;
}`
};

const LOCAL_HISTORY_KEY = 'intellicode_analysis_history';

export default function Dashboard() {
  const location = useLocation();
  const [code, setCode] = useState(SAMPLE_CODE.python);
  const [language, setLanguage] = useState('python');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [aiSummary, setAiSummary] = useState('');
  const [summaryStreaming, setSummaryStreaming] = useState(false);
  const [summaryError, setSummaryError] = useState(null);
  const summaryAbortRef = useRef(null);
  const [filename, setFilename] = useState('untitled');
  const [storeCode, setStoreCode] = useState(
    () => localStorage.getItem('intellicode_store_code') === 'true'
  );
  const [diffPreview, setDiffPreview] = useState(null);
  const [rescoring, setRescoring] = useState(false);
  const [scoreTransition, setScoreTransition] = useState(null);
  const [applyingAllFixes, setApplyingAllFixes] = useState(false);
  const [llmProviders, setLlmProviders] = useState([]);
  const [llmProvider, setLlmProvider] = useState('');
  const [explanationState, setExplanationState] = useState({});
  const [patchingIssueKey, setPatchingIssueKey] = useState(null);
  const [dismissingIssueKey, setDismissingIssueKey] = useState(null);
  const [focusLine, setFocusLine] = useState(null);
  const explainAbortRef = useRef({});
  const ResultsSkeleton = () => (
    <Card className="p-0 overflow-hidden border-border/40 animate-pulse" data-testid="analysis-skeleton">
      <div className="border-b border-border bg-accent/40 p-4 space-y-3">
        <div className="h-5 w-40 rounded bg-muted/60" />
        <div className="h-3 w-28 rounded bg-muted/50" />
        <div className="grid grid-cols-3 gap-2 pt-1">
          <div className="h-16 rounded bg-muted/50" />
          <div className="h-16 rounded bg-muted/50" />
          <div className="h-16 rounded bg-muted/50" />
        </div>
        <div className="flex gap-2 pt-1">
          <div className="h-7 w-20 rounded bg-muted/50" />
          <div className="h-7 w-24 rounded bg-muted/50" />
          <div className="h-7 w-28 rounded bg-muted/50" />
          <div className="h-7 w-24 rounded bg-muted/50" />
        </div>
      </div>
      <div className="p-4 space-y-3">
        <div className="h-16 rounded bg-muted/40" />
        <div className="h-16 rounded bg-muted/40" />
        <div className="h-16 rounded bg-muted/40" />
      </div>
    </Card>
  );

  useEffect(() => {
    const reopened = location.state?.reopen;
    if (!reopened) return;

    if (reopened.language) setLanguage(reopened.language);
    if (reopened.filename) setFilename(reopened.filename);
    if (reopened.full_code) setCode(reopened.full_code);
    else if (reopened.code_snippet) setCode(reopened.code_snippet);
    setResult(reopened.result_snapshot || reopened);
    setAiSummary(reopened.ai_summary || reopened.result_snapshot?.ai_summary || '');
    setSummaryStreaming(false);
    setSummaryError(null);
    setDiffPreview(null);
    setFocusLine(location.state?.focusLine || null);
    toast.success(`Re-opened analysis for ${reopened.filename || 'file'}`);
  }, [location.state]);

  const saveAnalysisToLocalHistory = (analysisResult, fullCode, fileName, lang) => {
    try {
      const existing = JSON.parse(localStorage.getItem(LOCAL_HISTORY_KEY) || '[]');
      const entry = {
        ...analysisResult,
        id: analysisResult.id || `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        filename: fileName || analysisResult.filename || 'untitled',
        language: lang || analysisResult.language || language,
        code_snippet: analysisResult.code_snippet || (fullCode ? fullCode.slice(0, 500) : ''),
        full_code: fullCode || '',
        timestamp: analysisResult.timestamp || new Date().toISOString(),
        total_issues: analysisResult.total_issues ?? (
          (analysisResult.bugs?.length || 0) +
          (analysisResult.security_issues?.length || 0) +
          (analysisResult.optimizations?.length || 0)
        ),
        result_snapshot: analysisResult,
      };

      const deduped = [entry, ...existing.filter((item) => item.id !== entry.id)].slice(0, 50);
      localStorage.setItem(LOCAL_HISTORY_KEY, JSON.stringify(deduped));
    } catch (error) {
      console.error('Failed to save local history:', error);
    }
  };

  const handleLanguageChange = (newLang) => {
    setLanguage(newLang);
    setCode(SAMPLE_CODE[newLang] || '');
    setResult(null);
    setAiSummary('');
    setSummaryError(null);
    setDiffPreview(null);
  };

  const startAiSummary = (analysisResult, sourceCode) => {
    summaryAbortRef.current?.abort();
    let fullSummary = '';
    setAiSummary('');
    setSummaryError(null);
    setSummaryStreaming(true);

    streamAiSummary(
      API,
      {
        code: sourceCode,
        language: analysisResult.language || language,
        analysis_id: analysisResult.id,
        bugs: analysisResult.bugs || [],
        security_issues: analysisResult.security_issues || [],
        optimizations: analysisResult.optimizations || [],
        provider: llmProvider || undefined,
      },
      {
        onChunk: (text) => {
          fullSummary += text;
          setAiSummary(fullSummary);
        },
        onDone: () => {
          setSummaryStreaming(false);
          setResult((prev) => {
            if (!prev) return prev;
            const updated = { ...prev, ai_summary: fullSummary };
            saveAnalysisToLocalHistory(
              updated,
              sourceCode,
              analysisResult.filename || filename,
              analysisResult.language || language
            );
            return updated;
          });
        },
        onError: (err) => {
          setSummaryStreaming(false);
          setSummaryError(err.message || 'AI summary unavailable');
        },
      }
    ).then((controller) => {
      summaryAbortRef.current = controller;
    });
  };

  useEffect(() => {
    fetchLlmProviders(API).then((providers) => {
      setLlmProviders(providers);
      const active = providers.find((p) => p.active && p.configured);
      const fallback = providers.find((p) => p.configured);
      setLlmProvider(active?.id || fallback?.id || providers[0]?.id || '');
    }).catch(() => {});
  }, []);

  useEffect(() => () => {
    summaryAbortRef.current?.abort();
    Object.values(explainAbortRef.current).forEach((c) => c?.abort?.());
  }, []);

  const reAnalyzeAfterFix = async (updatedCode, previousScore) => {
    setRescoring(true);
    try {
      const response = await axios.post(`${API}/analyze/preview`, {
        code: updatedCode,
        language,
        filename,
      });
      const newScore = response.data.code_health_score ?? getHealthScore(response.data);
      setResult(response.data);
      setScoreTransition({ from: previousScore, to: newScore });
      setTimeout(() => setScoreTransition(null), 5000);
      const delta = Math.round(newScore - previousScore);
      const deltaLabel = delta > 0 ? `+${delta}` : `${delta}`;
      toast.success(`Health score: ${Math.round(previousScore)} → ${Math.round(newScore)} (${deltaLabel})`);
      return response.data;
    } catch (error) {
      console.error('Re-score error:', error);
      toast.error('Fix applied, but re-analysis failed');
      return null;
    } finally {
      setRescoring(false);
    }
  };

  const handleMarkFalsePositive = async (issue) => {
    const key = issueKey(issue);
    setDismissingIssueKey(key);
    const previousScore = getHealthScore(result);
    try {
      await markFalsePositive(issue, {
        filename: result?.filename || filename,
        filepath: result?.filepath,
      });
      const refreshed = await reAnalyzeAfterFix(code, previousScore);
      if (refreshed) {
        toast.info('Marked as false positive — hidden on future scans in this workspace');
      }
    } catch (error) {
      console.error('False positive error:', error);
      toast.error(error.response?.data?.detail || 'Failed to save suppression');
    } finally {
      setDismissingIssueKey(null);
    }
  };

  const handlePreviewSuggestion = (issue) => {
    const afterFull = applyFixToCode(code, issue, language);
    const focusedDiff = createFocusedDiffPreview(code, afterFull);
    const currentScore = getHealthScore(result);
    const projectedScore = result
      ? estimateScoreAfterFixes(result, [issue])
      : currentScore;
    const projectedDelta = Math.round(projectedScore - currentScore);

    setDiffPreview({
      issue,
      before: focusedDiff.before,
      after: focusedDiff.after,
      fullAfter: afterFull,
      message: issue.message,
      isSafe: isSafeFixable(issue),
      projectedDelta,
      projectedScore,
    });
  };

  const handleExplainIssue = async (issue, juniorMode) => {
    if (!code.trim()) return;
    const key = issueKey(issue);
    explainAbortRef.current[key]?.abort();

    setExplanationState((prev) => ({
      ...prev,
      [key]: { text: '', loading: true, error: null, junior: juniorMode },
    }));

    let fullText = '';
    const controller = await streamIssueExplanation(
      API,
      {
        code,
        language,
        issue,
        junior_mode: juniorMode,
        provider: llmProvider || undefined,
      },
      {
        onChunk: (text) => {
          fullText += text;
          setExplanationState((prev) => ({
            ...prev,
            [key]: { ...prev[key], text: fullText, loading: true },
          }));
        },
        onDone: () => {
          setExplanationState((prev) => ({
            ...prev,
            [key]: { ...prev[key], text: fullText, loading: false },
          }));
        },
        onError: (err) => {
          setExplanationState((prev) => ({
            ...prev,
            [key]: { text: fullText, loading: false, error: err.message, junior: juniorMode },
          }));
        },
      }
    );
    explainAbortRef.current[key] = controller;
  };

  const handleAiPatchIssue = async (issue) => {
    if (!code.trim() || !result) return;
    const key = issueKey(issue);
    setPatchingIssueKey(key);
    try {
      const patchResult = await requestAiPatch(API, {
        code,
        language,
        issue,
        provider: llmProvider || undefined,
      });

      const focusedDiff = createFocusedDiffPreview(code, patchResult.patched_code);
      const currentScore = getHealthScore(result);

      setDiffPreview({
        issue,
        before: focusedDiff.before,
        after: focusedDiff.after,
        fullAfter: patchResult.patched_code,
        message: issue.message,
        isSafe: false,
        isAiPatch: true,
        aiExplanation: patchResult.explanation,
        issueResolved: patchResult.issue_resolved,
        recheck: patchResult.recheck,
        projectedDelta: Math.round((patchResult.recheck?.code_health_score ?? currentScore) - currentScore),
        projectedScore: patchResult.recheck?.code_health_score ?? currentScore,
      });

      if (patchResult.issue_resolved) {
        toast.success(`AI fix passed static re-check (${patchResult.issues_before} → ${patchResult.issues_after} issues)`);
      } else {
        toast.warning('AI patch applied but the flagged issue may still be present — review the diff');
      }
    } catch (error) {
      toast.error(error.message || 'AI patch failed');
    } finally {
      setPatchingIssueKey(null);
    }
  };

  const handleApplySuggestion = async () => {
    if (!diffPreview) return;
    const previousScore = getHealthScore(result);
    const updatedCode = diffPreview.fullAfter || diffPreview.after;
    setCode(updatedCode);
    setDiffPreview(null);
    await reAnalyzeAfterFix(updatedCode, previousScore);
  };

  const handleApplyAllSafeFixes = async () => {
    if (!result) return;
    const safeIssues = getSafeFixableIssues(result);
    if (!safeIssues.length) {
      toast.info('No safe fixes available for this analysis');
      return;
    }

    setApplyingAllFixes(true);
    const previousScore = getHealthScore(result);
    const updatedCode = applyAllSafeFixes(code, safeIssues, language);
    setCode(updatedCode);
    setDiffPreview(null);
    await reAnalyzeAfterFix(updatedCode, previousScore);
    setApplyingAllFixes(false);
  };

  const handleAnalyze = async () => {
    if (!code.trim()) {
      toast.error('Please enter some code to analyze');
      return;
    }

    setLoading(true);
    try {
      const response = await axios.post(`${API}/analyze`, {
        code,
        language,
        filename,
        store_code: storeCode,
      });
      setResult(response.data);
      saveAnalysisToLocalHistory(response.data, code, filename, language);
      setDiffPreview(null);
      startAiSummary(response.data, code);
      toast.success('Analysis complete!');
    } catch (error) {
      console.error('Analysis error:', error);
      toast.error(error.response?.data?.detail || 'Analysis failed');
    } finally {
      setLoading(false);
    }
  };

  const handleFileUpload = async (file) => {
    setLoading(true);
    try {
      const formData = new FormData();
      formData.append('file', file);

      const response = await axios.post(`${API}/analyze/file`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      });
      
      setResult(response.data);
      setDiffPreview(null);
      setFilename(file.name);
      
      // Read file content to display
      const text = await file.text();
      setCode(text);
      
      // Detect language
      const ext = file.name.split('.').pop().toLowerCase();
      const langMap = {
        py: 'python',
        js: 'javascript',
        ts: 'typescript',
        java: 'java',
        go: 'go',
        cs: 'csharp',
        cpp: 'cpp',
        cc: 'cpp',
        cxx: 'cpp',
        c: 'cpp'
      };
      const detectedLang = langMap[ext] || 'python';
      setLanguage(detectedLang);
      saveAnalysisToLocalHistory(response.data, text, file.name, detectedLang);
      startAiSummary(response.data, text);
      
      toast.success('File analyzed successfully!');
    } catch (error) {
      console.error('File upload error:', error);
      toast.error(error.response?.data?.detail || 'File upload failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-background">
      <Navbar />
      
      <div className="grid-bg min-h-[calc(100vh-64px)]">
        <div className="max-w-[1920px] mx-auto p-4 lg:p-6">
          {/* Header */}
          <div className="mb-6">
            {(location.state?.projectId || location.state?.reopen?.project_id) && (
              <Link
                to={`/projects/${location.state?.projectId || location.state?.reopen?.project_id}`}
                className="inline-flex items-center text-sm text-muted-foreground hover:text-primary mb-2"
                data-testid="back-to-project"
              >
                ← Back to {location.state?.projectName || location.state?.reopen?.project_name || 'project'}
              </Link>
            )}
            <h1 className="text-4xl font-bold tracking-tight mb-2" data-testid="dashboard-title">
              IntelliCode <span className="text-primary">Analyser</span>
            </h1>
            <p className="text-sm text-muted-foreground">
              Static rules find issues; AI explains and proposes fixes
            </p>
          </div>

          {/* Controls */}
          <div className="flex flex-wrap items-center gap-3 mb-4">
            <Select value={language} onValueChange={handleLanguageChange}>
              <SelectTrigger className="w-[180px]" data-testid="language-selector">
                <SelectValue placeholder="Select language" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="python">Python</SelectItem>
                <SelectItem value="javascript">JavaScript</SelectItem>
                <SelectItem value="typescript">TypeScript</SelectItem>
                <SelectItem value="java">Java</SelectItem>
                <SelectItem value="go">Go</SelectItem>
                <SelectItem value="csharp">C#</SelectItem>
                <SelectItem value="cpp">C/C++</SelectItem>
              </SelectContent>
            </Select>

            <FileUpload onUpload={handleFileUpload} disabled={loading} />

            {llmProviders.length > 0 && (
              <Select value={llmProvider} onValueChange={setLlmProvider}>
                <SelectTrigger className="w-[200px]" data-testid="llm-provider-selector">
                  <SelectValue placeholder="LLM provider" />
                </SelectTrigger>
                <SelectContent>
                  {llmProviders.map((provider) => (
                    <SelectItem
                      key={provider.id}
                      value={provider.id}
                      disabled={!provider.configured}
                    >
                      {provider.name}{provider.configured ? '' : ' (not configured)'}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}

            <div className="flex items-center gap-2" data-testid="store-code-toggle">
              <Switch
                id="store-code"
                checked={storeCode}
                onCheckedChange={(checked) => {
                  setStoreCode(checked);
                  localStorage.setItem('intellicode_store_code', String(checked));
                }}
              />
              <Label htmlFor="store-code" className="text-xs text-muted-foreground cursor-pointer">
                Save full source in history
              </Label>
            </div>

            <Button
              onClick={handleAnalyze}
              disabled={loading}
              className="bg-primary text-primary-foreground hover:bg-primary/90 glow-primary"
              data-testid="analyze-button"
            >
              {loading ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Analyzing...
                </>
              ) : (
                <>
                  <Play className="mr-2 h-4 w-4" />
                  Analyze Code
                </>
              )}
            </Button>
          </div>

          {/* Main Content */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Code Editor */}
            <Card className="p-0 overflow-hidden border-border/40" data-testid="code-editor-card">
              <div className="bg-accent/50 border-b border-border px-4 py-2 flex items-center justify-between">
                <span className="text-xs font-mono text-muted-foreground">{filename}</span>
                <span className="text-xs font-mono text-primary">{language.toUpperCase()}</span>
              </div>
              <CodeEditor
                value={code}
                onChange={setCode}
                language={language}
                diffPreview={diffPreview}
                onAnalyze={handleAnalyze}
                onApplyDiff={handleApplySuggestion}
                onCloseDiff={() => setDiffPreview(null)}
                scrollToLine={focusLine}
              />
            </Card>

            {/* Results */}
            <div className="space-y-4">
              {loading && !result ? (
                <ResultsSkeleton />
              ) : result ? (
                <AnalysisResults
                  result={result}
                  onPreviewSuggestion={handlePreviewSuggestion}
                  onApplyAllSafeFixes={handleApplyAllSafeFixes}
                  applyingAllFixes={applyingAllFixes}
                  rescoring={rescoring}
                  scoreTransition={scoreTransition}
                  aiSummary={aiSummary || result.ai_summary || ''}
                  summaryStreaming={summaryStreaming}
                  summaryError={summaryError}
                  onExplainIssue={handleExplainIssue}
                  onAiPatchIssue={handleAiPatchIssue}
                  onMarkFalsePositive={handleMarkFalsePositive}
                  explanationState={explanationState}
                  patchingIssueKey={patchingIssueKey}
                  dismissingIssueKey={dismissingIssueKey}
                  highlightLine={focusLine}
                />
              ) : (
                <Card className="p-8 border-border/40 border-dashed" data-testid="empty-state">
                  <div className="text-center space-y-3">
                    <div className="w-16 h-16 mx-auto bg-primary/10 rounded-sm flex items-center justify-center">
                      <Play className="w-8 h-8 text-primary" />
                    </div>
                    <h3 className="text-xl font-medium">Ready to Analyze</h3>
                    <p className="text-sm text-muted-foreground max-w-sm mx-auto">
                      Write or paste your code, select a language, and click Analyze Code to get started.
                    </p>
                  </div>
                </Card>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}