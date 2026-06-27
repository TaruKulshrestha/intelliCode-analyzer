import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Shield, Zap, TrendingUp, Activity, Brain, CheckCircle, Copy, Check, Wand2, Loader2, ArrowRight, Sparkles, GraduationCap, Ban } from 'lucide-react';
import {
  estimateScoreAfterFixes,
  getHealthScore,
  getSafeFixableIssues,
  isSafeFixable,
  issueKey,
} from '@/utils/fixEngine';
import { ResponsiveContainer, BarChart, CartesianGrid, XAxis, YAxis, Tooltip, Bar } from 'recharts';
import { fetchSuppressionAnalytics } from '@/lib/suppressions';

/* Circular health score gauge */
function HealthGauge({ score, scoreTransition, rescoring }) {
  const r = 36;
  const circ = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(100, Math.round(score)));
  const dash = (pct / 100) * circ;
  const color = pct >= 75 ? '#00ff88' : pct >= 50 ? '#ffa200' : '#ff4141';
  const label = pct >= 75 ? 'Excellent' : pct >= 50 ? 'Fair' : 'Needs work';

  return (
    <div className="flex flex-col items-center gap-1">
      {scoreTransition && (
        <div
          className="flex items-center gap-1.5 px-2 py-1 rounded mb-1 fade-up"
          style={{
            background: 'rgba(0,255,136,0.08)',
            border: '1px solid rgba(0,255,136,0.2)',
            fontFamily: 'JetBrains Mono',
            fontSize: '11px',
            color: '#00ff88',
          }}
          data-testid="score-transition"
        >
          <span style={{ color: 'rgba(140,140,160,1)' }}>{Math.round(scoreTransition.from)}</span>
          <ArrowRight className="w-3 h-3" />
          <span style={{ fontWeight: 700 }}>{Math.round(scoreTransition.to)}</span>
        </div>
      )}
      <div className="relative">
        {rescoring && (
          <div className="absolute inset-0 flex items-center justify-center z-10">
            <Loader2 className="w-5 h-5 animate-spin" style={{ color: '#00ff88' }} />
          </div>
        )}
        <svg width="90" height="90" viewBox="0 0 90 90" style={{ opacity: rescoring ? 0.4 : 1, transition: 'opacity 0.2s' }}>
          <circle cx="45" cy="45" r={r} fill="none" stroke="rgba(30,30,42,1)" strokeWidth="6" />
          <circle
            cx="45" cy="45" r={r}
            fill="none"
            stroke={color}
            strokeWidth="6"
            strokeDasharray={`${dash} ${circ - dash}`}
            strokeDashoffset={circ * 0.25}
            strokeLinecap="round"
            style={{ transition: 'stroke-dasharray 1s ease', filter: `drop-shadow(0 0 6px ${color})` }}
          />
          <text x="45" y="42" textAnchor="middle" fontSize="18" fontWeight="700" fill={color} fontFamily="JetBrains Mono">{pct}</text>
          <text x="45" y="56" textAnchor="middle" fontSize="9" fill="rgba(140,140,160,1)" fontFamily="Space Grotesk">{label}</text>
        </svg>
      </div>
      <span style={{ fontSize: '10px', color: 'rgba(100,100,120,1)', fontFamily: 'JetBrains Mono', letterSpacing: '0.08em' }}>
        HEALTH SCORE
      </span>
    </div>
  );
}

/* Bulk safe-fix banner with simulated score lift */
function SafeFixesBanner({ safeCount, projectedDelta, onApplyAllSafeFixes, applyingAllFixes, disabled }) {
  if (!safeCount) return null;

  return (
    <div
      className="mx-4 mb-3 rounded p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 fade-up"
      style={{
        background: 'rgba(0,255,136,0.05)',
        border: '1px solid rgba(0,255,136,0.18)',
      }}
      data-testid="safe-fixes-banner"
    >
      <div className="flex items-start gap-2">
        <Wand2 className="w-4 h-4 mt-0.5 shrink-0" style={{ color: '#00ff88' }} />
        <div>
          <p style={{ fontSize: '12px', color: 'rgb(210,210,225)', fontFamily: 'Space Grotesk' }}>
            Fixing <strong>{safeCount}</strong> safe issue{safeCount !== 1 ? 's' : ''} would raise score by{' '}
            <strong style={{ color: '#00ff88' }}>~{Math.max(0, projectedDelta)}</strong> point{projectedDelta !== 1 ? 's' : ''}
          </p>
          <p style={{ fontSize: '10px', color: 'rgba(100,100,120,1)', fontFamily: 'JetBrains Mono', marginTop: '2px' }}>
            var→let · bare except · ==→=== · mutable defaults
          </p>
        </div>
      </div>
      <button
        type="button"
        onClick={onApplyAllSafeFixes}
        disabled={disabled || applyingAllFixes}
        className="shrink-0 text-xs px-3 py-1.5 rounded font-medium transition-colors disabled:opacity-50"
        style={{
          background: 'rgba(0,255,136,0.12)',
          border: '1px solid rgba(0,255,136,0.3)',
          color: '#00ff88',
          fontFamily: 'Space Grotesk',
        }}
        data-testid="apply-all-safe-fixes"
      >
        {applyingAllFixes ? (
          <span className="flex items-center gap-1.5">
            <Loader2 className="w-3 h-3 animate-spin" />
            Applying…
          </span>
        ) : (
          'Apply all safe fixes'
        )}
      </button>
    </div>
  );
}

/* Stat card */
function StatCard({ icon: Icon, label, value, colorClass, textColor }) {
  return (
    <div
      className={`relative overflow-hidden rounded p-3 ${colorClass}`}
      style={{ background: 'rgb(8,8,12)', border: '1px solid rgba(30,30,42,1)' }}
    >
      <div className="flex items-center gap-2 mb-1.5">
        <Icon className="w-3.5 h-3.5" style={{ color: textColor }} />
        <span style={{ fontSize: '10px', color: 'rgba(100,100,120,1)', fontFamily: 'JetBrains Mono', letterSpacing: '0.06em', textTransform: 'uppercase' }}>
          {label}
        </span>
      </div>
      <p style={{ fontSize: '28px', fontWeight: 700, color: textColor, fontFamily: 'Syne, sans-serif', lineHeight: 1 }}>
        {value}
      </p>
    </div>
  );
}

/* Issue row */
function IssueRow({
  issue,
  idx,
  onPreviewSuggestion,
  onExplainIssue,
  onAiPatchIssue,
  onMarkFalsePositive,
  explanationState,
  patching,
  dismissing,
  highlightLine,
}) {
  const rowRef = useRef(null);
  const isHighlighted = Boolean(highlightLine && issue.line === highlightLine);

  useEffect(() => {
    if (isHighlighted && rowRef.current) {
      rowRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [isHighlighted]);
  const [copied, setCopied] = useState(false);
  const [juniorMode, setJuniorMode] = useState(false);
  const key = issueKey(issue);
  const explain = explanationState?.[key];
  const sev = issue.severity || 'low';
  const colors = {
    high:   { dot: '#ff4141', bg: 'rgba(255,65,65,0.06)', border: 'rgba(255,65,65,0.15)', chip: 'chip-red' },
    medium: { dot: '#ffa200', bg: 'rgba(255,162,0,0.06)', border: 'rgba(255,162,0,0.15)', chip: 'chip-amber' },
    low:    { dot: '#4488ff', bg: 'rgba(68,136,255,0.06)', border: 'rgba(68,136,255,0.15)', chip: 'chip-blue' },
  };
  const c = colors[sev] || colors.low;

  const copy = () => {
    navigator.clipboard.writeText(issue.suggestion || issue.message || '');
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div
      ref={rowRef}
      className="group rounded p-3 mb-2 fade-up"
      style={{
        background: c.bg,
        border: isHighlighted ? `2px solid ${c.dot}` : `1px solid ${c.border}`,
        animationDelay: `${idx * 0.04}s`,
        animationFillMode: 'both',
        boxShadow: isHighlighted ? `0 0 0 1px ${c.dot}33` : undefined,
      }}
      data-testid={`issue-${issue.category}-line-${issue.line}`}
    >
      <div className="flex items-start justify-between gap-2 mb-1.5">
        <div className="flex items-center gap-2 flex-wrap">
          {issue.line && (
            <span style={{ fontFamily: 'JetBrains Mono', fontSize: '11px', color: 'rgba(100,100,120,1)' }} data-testid="issue-line">
              L{issue.line}
            </span>
          )}
          <span className={`chip ${c.chip}`}>{sev}</span>
          {issue.category && <span className="chip chip-muted">{issue.category}</span>}
          {issue.source && (
            <span className="chip chip-muted" title={issue.rule_id || issue.source}>
              {issue.source}
            </span>
          )}
          {issue.confidence && (
            <span
              className="chip chip-muted"
              title={`Confidence: ${issue.confidence}`}
              style={{ opacity: issue.confidence === 'high' ? 1 : 0.75 }}
            >
              {issue.confidence}
            </span>
          )}
          {isSafeFixable(issue) && (
            <span className="chip chip-green" title="Low-risk auto-fix available">
              safe fix
            </span>
          )}
          {issue.rule_id && (
            <span
              style={{ fontFamily: 'JetBrains Mono', fontSize: '10px', color: 'rgba(100,100,120,0.85)' }}
              title="Rule ID"
            >
              {issue.rule_id}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1 flex-wrap justify-end">
          {onExplainIssue && (
            <>
              <button
                type="button"
                onClick={() => setJuniorMode((v) => !v)}
                className={`text-[10px] px-2 py-1 rounded border transition-colors ${
                  juniorMode ? 'border-purple-400/40 text-purple-300 bg-purple-500/10' : 'border-border/40 text-muted-foreground'
                }`}
                title="Explain like I'm junior"
                data-testid="junior-mode-toggle"
              >
                <GraduationCap className="w-3 h-3 inline mr-1" />
                Junior
              </button>
              <button
                type="button"
                onClick={() => onExplainIssue(issue, juniorMode)}
                disabled={explain?.loading}
                className="text-[10px] px-2 py-1 rounded border border-purple-500/25 text-purple-300 hover:bg-purple-500/10 disabled:opacity-50"
                data-testid="explain-issue"
              >
                {explain?.loading ? (
                  <Loader2 className="w-3 h-3 animate-spin inline" />
                ) : (
                  <>
                    <Sparkles className="w-3 h-3 inline mr-1" />
                    Explain
                  </>
                )}
              </button>
            </>
          )}
          {onMarkFalsePositive && issue.rule_id && (
            <button
              type="button"
              onClick={() => onMarkFalsePositive(issue)}
              disabled={dismissing}
              className="text-[10px] px-2 py-1 rounded border border-muted-foreground/25 text-muted-foreground hover:bg-muted/20 disabled:opacity-50"
              title="Mark as false positive — hide on future scans in this workspace"
              data-testid="mark-false-positive"
            >
              {dismissing ? (
                <Loader2 className="w-3 h-3 animate-spin inline" />
              ) : (
                <>
                  <Ban className="w-3 h-3 inline mr-1" />
                  False positive
                </>
              )}
            </button>
          )}
          {onAiPatchIssue && (
            <button
              type="button"
              onClick={() => onAiPatchIssue(issue)}
              disabled={patching}
              className="text-[10px] px-2 py-1 rounded border border-primary/25 text-primary hover:bg-primary/10 disabled:opacity-50"
              data-testid="ai-patch-issue"
            >
              {patching ? (
                <Loader2 className="w-3 h-3 animate-spin inline" />
              ) : (
                <>
                  <Wand2 className="w-3 h-3 inline mr-1" />
                  AI Fix
                </>
              )}
            </button>
          )}
          {issue.suggestion && (
            <button
              onClick={copy}
              className="opacity-0 group-hover:opacity-100 transition-opacity p-1 rounded"
              style={{ color: 'rgba(140,140,160,1)' }}
              title="Copy suggestion"
              type="button"
            >
              {copied ? <Check className="w-3 h-3" style={{ color: '#00ff88' }} /> : <Copy className="w-3 h-3" />}
            </button>
          )}
          {issue.suggestion && onPreviewSuggestion && (
            <button
              onClick={() => onPreviewSuggestion(issue)}
              className="text-[10px] px-2 py-1 rounded border border-primary/20 text-primary hover:bg-primary/10"
              type="button"
              data-testid="preview-suggestion-diff"
            >
              Diff
            </button>
          )}
        </div>
      </div>
      <p style={{ fontSize: '13px', color: 'rgb(200,200,215)', marginBottom: issue.suggestion || explain?.text ? '8px' : 0 }} data-testid="issue-message">
        {issue.message}
      </p>
      {explain?.error && (
        <p style={{ fontSize: '12px', color: 'rgba(255,162,0,0.9)', marginBottom: '8px' }} data-testid="issue-explain-error">
          {explain.error}
        </p>
      )}
      {explain?.text && (
        <div
          className="rounded p-3 mb-2"
          style={{
            background: 'rgba(120,85,255,0.08)',
            border: '1px solid rgba(120,85,255,0.2)',
          }}
          data-testid="issue-ai-explanation"
        >
          <p style={{ fontSize: '10px', color: '#a080ff', fontFamily: 'JetBrains Mono', marginBottom: '6px', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
            {explain.junior ? 'Junior explanation' : 'AI explanation'}
          </p>
          <p style={{ fontSize: '12px', color: 'rgba(210,210,225,1)', lineHeight: 1.6 }}>
            {explain.text}
            {explain.loading && <span className="animate-pulse">▌</span>}
          </p>
        </div>
      )}
      {issue.explanation && !explain?.text && (
        <p
          style={{
            fontSize: '12px',
            color: 'rgba(180,180,200,1)',
            marginBottom: issue.suggestion ? '8px' : 0,
          }}
          data-testid="issue-explanation"
        >
          {issue.explanation}
        </p>
      )}
      {issue.suggestion && (
        <p
          style={{
            fontSize: '12px',
            color: '#00ff88',
            fontFamily: 'JetBrains Mono',
            background: 'rgba(0,255,136,0.06)',
            border: '1px solid rgba(0,255,136,0.12)',
            borderRadius: '4px',
            padding: '6px 10px',
          }}
          data-testid="issue-suggestion"
        >
          ⚡ {issue.suggestion}
        </p>
      )}
    </div>
  );
}

/* Empty state */
function Empty({ label }) {
  return (
    <div className="flex flex-col items-center justify-center py-16 gap-3">
      <div style={{ width: 48, height: 48, borderRadius: 8, background: 'rgba(0,255,136,0.06)', border: '1px solid rgba(0,255,136,0.12)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <CheckCircle className="w-6 h-6" style={{ color: '#00ff88' }} />
      </div>
      <p style={{ fontSize: '13px', color: 'rgba(100,100,120,1)' }}>{label}</p>
    </div>
  );
}

/* Tab button */
function TabBtn({ active, onClick, icon: Icon, label, count, activeColor, activeChipClass }) {
  return (
    <button
      onClick={onClick}
      className="flex items-center gap-1.5 px-3 py-2.5 text-xs font-medium transition-all border-b-2"
      style={{
        fontFamily: 'Space Grotesk, sans-serif',
        color: active ? activeColor : 'rgba(100,100,120,1)',
        borderBottomColor: active ? activeColor : 'transparent',
        background: 'transparent',
        whiteSpace: 'nowrap',
      }}
      type="button"
    >
      <Icon className="w-3.5 h-3.5" />
      {label}
      <span className={`chip ${active ? activeChipClass : 'chip-muted'}`}>{count}</span>
    </button>
  );
}

/* AI risk summary — streamed from LLM */
function AiSummaryCard({ summary, streaming, error }) {
  if (!summary && !streaming && !error) return null;

  return (
    <div
      className="mx-4 mb-4 rounded p-4 fade-up"
      style={{
        background: 'rgba(120,85,255,0.06)',
        border: '1px solid rgba(120,85,255,0.22)',
      }}
      data-testid="ai-summary-card"
    >
      <div className="flex items-center gap-2 mb-2">
        <Brain className="w-4 h-4" style={{ color: '#a080ff' }} />
        <span
          style={{
            fontSize: '11px',
            color: '#a080ff',
            fontFamily: 'JetBrains Mono',
            textTransform: 'uppercase',
            letterSpacing: '0.06em',
          }}
        >
          AI Explains &amp; Prioritizes
        </span>
        {streaming && (
          <span
            className="inline-block w-1.5 h-3.5 ml-1 animate-pulse"
            style={{ background: '#a080ff' }}
            aria-hidden
          />
        )}
      </div>
      <p style={{ fontSize: '11px', color: 'rgba(140,140,160,1)', marginBottom: '8px', fontFamily: 'Space Grotesk' }}>
        Static rules find issues; AI explains risks and fix approaches.
      </p>
      {error && !summary && (
        <p style={{ fontSize: '12px', color: 'rgba(255,162,0,0.9)', fontFamily: 'Space Grotesk' }} data-testid="ai-summary-error">
          {error}
        </p>
      )}
      {(summary || streaming) && (
        <p
          style={{
            fontSize: '13px',
            lineHeight: 1.65,
            color: 'rgb(210,210,225)',
            fontFamily: 'Space Grotesk',
          }}
          data-testid="ai-summary-text"
        >
          {summary}
          {streaming && !summary && (
            <span style={{ color: 'rgba(140,140,160,1)' }}>Analyzing risks…</span>
          )}
        </p>
      )}
    </div>
  );
}

/* Suppression analytics card */
function SuppressionAnalyticsCard({ analytics, loading }) {
  if (loading) {
    return (
      <div
        className="rounded p-4 flex items-center gap-2"
        style={{ background: 'rgb(10,10,16)', border: '1px solid rgba(30,30,42,1)' }}
        data-testid="suppression-analytics-loading"
      >
        <Loader2 className="w-4 h-4 animate-spin" style={{ color: 'rgba(140,140,160,1)' }} />
        <span style={{ fontSize: '12px', color: 'rgba(140,140,160,1)' }}>Loading dismissals…</span>
      </div>
    );
  }

  if (!analytics?.total) return null;

  return (
    <div
      className="rounded p-4"
      style={{ background: 'rgb(10,10,16)', border: '1px solid rgba(30,30,42,1)' }}
      data-testid="suppression-analytics"
    >
      <div className="flex items-center gap-2 mb-3">
        <Ban className="w-4 h-4" style={{ color: 'rgba(140,140,160,1)' }} />
        <span
          style={{
            fontSize: '11px',
            color: 'rgba(140,140,160,1)',
            fontFamily: 'JetBrains Mono',
            textTransform: 'uppercase',
            letterSpacing: '0.06em',
          }}
        >
          Workspace dismissals ({analytics.total})
        </span>
      </div>
      <p style={{ fontSize: '11px', color: 'rgba(100,100,120,1)', marginBottom: '10px' }}>
        Top rules marked false positive or won&apos;t fix
      </p>
      <div className="space-y-2">
        {(analytics.top_rules || []).map((rule) => (
          <div
            key={`${rule.rule_id}-${rule.reason}`}
            className="flex items-center justify-between px-3 py-2 rounded"
            style={{ background: 'rgba(30,30,42,0.5)' }}
          >
            <span
              style={{
                fontSize: '11px',
                fontFamily: 'JetBrains Mono',
                color: 'rgb(200,200,215)',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
                maxWidth: '70%',
              }}
              title={rule.rule_id}
            >
              {rule.rule_id}
            </span>
            <span style={{ fontSize: '11px', color: 'rgba(140,140,160,1)' }}>
              {rule.count}× · {rule.reason === 'wont_fix' ? "won't fix" : 'false positive'}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

/* Main component */
export default function AnalysisResults({
  result,
  onPreviewSuggestion,
  onApplyAllSafeFixes,
  applyingAllFixes,
  rescoring,
  scoreTransition,
  aiSummary,
  summaryStreaming,
  summaryError,
  onExplainIssue,
  onAiPatchIssue,
  onMarkFalsePositive,
  explanationState,
  patchingIssueKey,
  dismissingIssueKey,
  highlightLine,
}) {
  const [tab, setTab] = useState('bugs');
  const [suppressionAnalytics, setSuppressionAnalytics] = useState(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(false);

  useEffect(() => {
    if (!highlightLine || !result) return;
    if ((result.security_issues || []).some((issue) => issue.line === highlightLine)) {
      setTab('security');
    } else if ((result.optimizations || []).some((issue) => issue.line === highlightLine)) {
      setTab('opts');
    } else {
      setTab('bugs');
    }
  }, [highlightLine, result]);

  useEffect(() => {
    if (tab !== 'metrics') return;
    let cancelled = false;
    setAnalyticsLoading(true);
    fetchSuppressionAnalytics()
      .then((data) => {
        if (!cancelled) setSuppressionAnalytics(data);
      })
      .catch(() => {
        if (!cancelled) setSuppressionAnalytics(null);
      })
      .finally(() => {
        if (!cancelled) setAnalyticsLoading(false);
      });
    return () => { cancelled = true; };
  }, [tab]);

  const bugs = result.bugs || [];
  const security = result.security_issues || [];
  const opts = result.optimizations || [];
  const total = result.total_issues || (bugs.length + security.length + opts.length);

  const healthScore = getHealthScore(result);
  const safeFixableIssues = getSafeFixableIssues(result);
  const safeFixCount = safeFixableIssues.length;
  const projectedScoreAfterSafeFixes = estimateScoreAfterFixes(result, safeFixableIssues);
  const projectedSafeDelta = Math.round(projectedScoreAfterSafeFixes - healthScore);

  const storedSuppressionCount = (result.suppressions_applied || []).filter(
    (s) => s.source === 'stored'
  ).length;

  const tabDefs = [
    { id: 'bugs', Icon: AlertTriangle, label: 'Bugs', count: bugs.length, color: '#ff6565', chipClass: 'chip-red' },
    { id: 'security', Icon: Shield, label: 'Security', count: security.length, color: '#ffa200', chipClass: 'chip-amber' },
    { id: 'opts', Icon: Zap, label: 'Optimizations', count: opts.length, color: '#00ff88', chipClass: 'chip-green' },
    { id: 'metrics', Icon: TrendingUp, label: 'Metrics', count: '—', color: '#a080ff', chipClass: 'chip-purple' },
  ];
  const issueChartData = [
    { name: 'Bugs', count: bugs.length, fill: '#ff6565' },
    { name: 'Security', count: security.length, fill: '#ffa200' },
    { name: 'Optimizations', count: opts.length, fill: '#00ff88' },
  ];

  const complexity = result.complexity || {};
  const cc = result.complexity?.cyclomatic_complexity ?? result.complexity;
  const maint = result.maintainability_index || result.complexity?.maintainability_index;

  return (
    <div
      className="rounded overflow-hidden flex flex-col fade-up neon-border"
      style={{ background: 'rgb(8,8,12)', minHeight: '600px' }}
      data-testid="analysis-results"
    >
      {/* Header */}
      <div style={{ borderBottom: '1px solid rgba(30,30,42,1)' }}>
        <div className="flex items-center justify-between p-4 pb-3">
          <div>
            <div className="flex items-center gap-2 mb-0.5">
              <Activity className="w-4 h-4" style={{ color: '#00ff88' }} />
              <span style={{ fontFamily: 'Syne, sans-serif', fontWeight: 700, fontSize: '15px', color: '#fff' }}>
                Analysis Report
              </span>
            </div>
            <p style={{ fontSize: '11px', color: 'rgba(100,100,120,1)', fontFamily: 'JetBrains Mono' }}>
              {total} issue{total !== 1 ? 's' : ''} from static rules
              {storedSuppressionCount > 0 && (
                <span style={{ color: 'rgba(140,140,160,0.9)' }}>
                  {' '}· {storedSuppressionCount} hidden by workspace dismissals
                </span>
              )}
            </p>
          </div>
          <HealthGauge score={healthScore} scoreTransition={scoreTransition} rescoring={rescoring} />
        </div>

        {/* Stat row */}
        <SafeFixesBanner
          safeCount={safeFixCount}
          projectedDelta={projectedSafeDelta}
          onApplyAllSafeFixes={onApplyAllSafeFixes}
          applyingAllFixes={applyingAllFixes}
          disabled={rescoring}
        />
        <AiSummaryCard summary={aiSummary} streaming={summaryStreaming} error={summaryError} />
        <div className="grid grid-cols-3 gap-2 px-4 pb-4">
          <StatCard icon={AlertTriangle} label="Bugs" value={bugs.length} colorClass="stat-red" textColor="#ff6565" />
          <StatCard icon={Shield} label="Security" value={security.length} colorClass="stat-amber" textColor="#ffa200" />
          <StatCard icon={Zap} label="Optims" value={opts.length} colorClass="stat-green" textColor="#00ff88" />
        </div>

        {/* Tabs */}
        <div className="flex overflow-x-auto px-2" style={{ borderTop: '1px solid rgba(30,30,42,0.5)' }}>
          {tabDefs.map((t) => (
            <TabBtn
              key={t.id}
              active={tab === t.id}
              onClick={() => setTab(t.id)}
              icon={t.Icon}
              label={t.label}
              count={t.count}
              activeColor={t.color}
              activeChipClass={t.chipClass}
            />
          ))}
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-4" style={{ maxHeight: '460px' }}>
        {tab === 'bugs' && (
          bugs.length === 0
            ? <Empty label="No bugs detected — great work!" />
            : bugs.map((b, i) => (
              <IssueRow
                key={i}
                issue={b}
                idx={i}
                onPreviewSuggestion={onPreviewSuggestion}
                onExplainIssue={onExplainIssue}
                onAiPatchIssue={onAiPatchIssue}
                onMarkFalsePositive={onMarkFalsePositive}
                explanationState={explanationState}
                patching={patchingIssueKey === issueKey(b)}
                dismissing={dismissingIssueKey === issueKey(b)}
                highlightLine={highlightLine}
              />
            ))
        )}
        {tab === 'security' && (
          security.length === 0
            ? <Empty label="No security issues found" />
            : security.map((s, i) => (
              <IssueRow
                key={i}
                issue={s}
                idx={i}
                onPreviewSuggestion={onPreviewSuggestion}
                onExplainIssue={onExplainIssue}
                onAiPatchIssue={onAiPatchIssue}
                onMarkFalsePositive={onMarkFalsePositive}
                explanationState={explanationState}
                patching={patchingIssueKey === issueKey(s)}
                dismissing={dismissingIssueKey === issueKey(s)}
                highlightLine={highlightLine}
              />
            ))
        )}
        {tab === 'opts' && (
          opts.length === 0
            ? <Empty label="No optimization suggestions" />
            : opts.map((o, i) => (
              <IssueRow
                key={i}
                issue={o}
                idx={i}
                onPreviewSuggestion={onPreviewSuggestion}
                onExplainIssue={onExplainIssue}
                onAiPatchIssue={onAiPatchIssue}
                onMarkFalsePositive={onMarkFalsePositive}
                explanationState={explanationState}
                patching={patchingIssueKey === issueKey(o)}
                dismissing={dismissingIssueKey === issueKey(o)}
                highlightLine={highlightLine}
              />
            ))
        )}
        {tab === 'metrics' && (
          <div className="space-y-3">
            <SuppressionAnalyticsCard analytics={suppressionAnalytics} loading={analyticsLoading} />
            <div
              className="rounded p-4"
              style={{ background: 'rgb(10,10,16)', border: '1px solid rgba(30,30,42,1)' }}
              data-testid="issue-count-chart"
            >
              <div className="flex items-center gap-2 mb-3">
                <TrendingUp className="w-4 h-4" style={{ color: '#a080ff' }} />
                <span
                  style={{
                    fontSize: '11px',
                    color: 'rgba(140,140,160,1)',
                    fontFamily: 'JetBrains Mono',
                    textTransform: 'uppercase',
                    letterSpacing: '0.06em'
                  }}
                >
                  Issue Distribution
                </span>
              </div>
              <div style={{ width: '100%', height: 180 }}>
                <ResponsiveContainer>
                  <BarChart data={issueChartData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(140,140,160,0.15)" />
                    <XAxis
                      dataKey="name"
                      tick={{ fill: 'rgba(140,140,160,1)', fontSize: 11 }}
                      axisLine={{ stroke: 'rgba(140,140,160,0.2)' }}
                      tickLine={{ stroke: 'rgba(140,140,160,0.2)' }}
                    />
                    <YAxis
                      allowDecimals={false}
                      tick={{ fill: 'rgba(140,140,160,1)', fontSize: 11 }}
                      axisLine={{ stroke: 'rgba(140,140,160,0.2)' }}
                      tickLine={{ stroke: 'rgba(140,140,160,0.2)' }}
                    />
                    <Tooltip
                      cursor={{ fill: 'rgba(160,128,255,0.08)' }}
                      contentStyle={{
                        background: 'rgb(12,12,18)',
                        border: '1px solid rgba(160,128,255,0.25)',
                        borderRadius: '6px',
                        color: 'rgb(220,220,235)',
                        fontSize: '12px'
                      }}
                    />
                    <Bar dataKey="count" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
            {(cc !== undefined || maint !== undefined) && (
              <div className="grid grid-cols-2 gap-3">
                {cc !== undefined && (
                  <div className="rounded p-4" style={{ background: 'rgba(120,85,255,0.06)', border: '1px solid rgba(120,85,255,0.18)' }}>
                    <div className="flex items-center gap-2 mb-2">
                      <TrendingUp className="w-4 h-4" style={{ color: '#a080ff' }} />
                      <span style={{ fontSize: '11px', color: 'rgba(140,140,160,1)', fontFamily: 'JetBrains Mono', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                        Cyclomatic
                      </span>
                    </div>
                    <p style={{ fontSize: '36px', fontWeight: 700, color: '#a080ff', fontFamily: 'Syne, sans-serif', lineHeight: 1 }} data-testid="cyclomatic-complexity">{cc}</p>
                    <p style={{ fontSize: '11px', color: 'rgba(100,100,120,1)', marginTop: '4px' }}>
                      {cc < 5 ? 'Simple' : cc < 10 ? 'Moderate' : cc < 20 ? 'Complex' : 'Very Complex'}
                    </p>
                  </div>
                )}
                {maint !== undefined && (
                  <div className="rounded p-4" style={{ background: 'rgba(0,255,136,0.06)', border: '1px solid rgba(0,255,136,0.18)' }}>
                    <div className="flex items-center gap-2 mb-2">
                      <Activity className="w-4 h-4" style={{ color: '#00ff88' }} />
                      <span style={{ fontSize: '11px', color: 'rgba(140,140,160,1)', fontFamily: 'JetBrains Mono', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                        Maintainability
                      </span>
                    </div>
                    <p style={{ fontSize: '36px', fontWeight: 700, color: '#00ff88', fontFamily: 'Syne, sans-serif', lineHeight: 1 }} data-testid="maintainability-index">{maint}</p>
                    <p style={{ fontSize: '11px', color: 'rgba(100,100,120,1)', marginTop: '4px' }}>
                      {maint > 85 ? 'Excellent' : maint > 65 ? 'Good' : maint > 50 ? 'Fair' : 'Needs Improvement'}
                    </p>
                  </div>
                )}
              </div>
            )}

            {complexity.estimated_time_complexity && (
              <div className="rounded p-4" style={{ background: 'rgba(120,85,255,0.05)', border: '1px solid rgba(120,85,255,0.15)' }}>
                <div className="flex items-center gap-2 mb-2">
                  <Brain className="w-4 h-4" style={{ color: '#a080ff' }} />
                  <span style={{ fontSize: '11px', color: 'rgba(140,140,160,1)', fontFamily: 'JetBrains Mono', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                    Est. Time Complexity
                  </span>
                </div>
                <p style={{ fontSize: '24px', fontWeight: 700, fontFamily: 'JetBrains Mono', color: '#a080ff' }} data-testid="time-complexity">
                  {complexity.estimated_time_complexity}
                </p>
              </div>
            )}

            {complexity.halstead_metrics && Object.keys(complexity.halstead_metrics).length > 0 && (
              <div className="rounded p-4" style={{ background: 'rgb(10,10,16)', border: '1px solid rgba(30,30,42,1)' }}>
                <div className="flex items-center gap-2 mb-3">
                  <Activity className="w-4 h-4" style={{ color: 'rgba(140,140,160,1)' }} />
                  <span style={{ fontSize: '11px', color: 'rgba(140,140,160,1)', fontFamily: 'JetBrains Mono', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                    Halstead Metrics
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  {Object.entries(complexity.halstead_metrics).map(([k, v]) => (
                    <div key={k} className="flex justify-between items-center px-3 py-2 rounded" style={{ background: 'rgba(30,30,42,0.5)' }}>
                      <span style={{ fontSize: '11px', color: 'rgba(100,100,120,1)', textTransform: 'capitalize' }}>{k}</span>
                      <span style={{ fontSize: '12px', fontFamily: 'JetBrains Mono', color: 'rgb(200,200,215)' }}>
                        {typeof v === 'number' ? v.toFixed(2) : v}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {result.function_count !== undefined && (
              <div className="grid grid-cols-2 gap-3">
                <div className="rounded p-4" style={{ background: 'rgb(10,10,16)', border: '1px solid rgba(30,30,42,1)' }}>
                  <p style={{ fontSize: '10px', color: 'rgba(100,100,120,1)', fontFamily: 'JetBrains Mono', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 8 }}>Functions</p>
                  <p style={{ fontSize: '32px', fontWeight: 700, color: '#4488ff', fontFamily: 'Syne' }}>{result.function_count}</p>
                </div>
                <div className="rounded p-4" style={{ background: 'rgb(10,10,16)', border: '1px solid rgba(30,30,42,1)' }}>
                  <p style={{ fontSize: '10px', color: 'rgba(100,100,120,1)', fontFamily: 'JetBrains Mono', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 8 }}>Max Nesting</p>
                  <p style={{ fontSize: '32px', fontWeight: 700, color: result.max_nesting_depth > 5 ? '#ff6565' : '#ffa200', fontFamily: 'Syne' }}>{result.max_nesting_depth}</p>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}