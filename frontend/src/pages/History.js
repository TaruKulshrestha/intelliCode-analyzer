import React, { useState, useEffect, useRef } from 'react';
import axios from 'axios';
import { API } from '@/App';
import { useNavigate } from 'react-router-dom';
import Navbar from '@/components/Navbar';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Clock, AlertTriangle, Shield, Zap, TrendingUp, GitCompare, X, Brain, Loader2 } from 'lucide-react';
import { format } from 'date-fns';
import { compareAnalyses, streamCompareSummary } from '@/utils/aiAssist';
import {
  LineChart,
  Line,
  ResponsiveContainer,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
} from 'recharts';

const LOCAL_HISTORY_KEY = 'intellicode_analysis_history';

const TREND_LINE_COLORS = ['#00ff88', '#a080ff', '#ffa200', '#ff6565', '#4dabf7', '#e599f7', '#63e6be', '#ffd43b'];

function getHealthScore(entry) {
  if (typeof entry.code_health_score === 'number' && !Number.isNaN(entry.code_health_score)) {
    return entry.code_health_score;
  }
  const bugs = entry.bugs?.length || 0;
  const security = entry.security_issues?.length || 0;
  const opts = entry.optimizations?.length || 0;
  const rawScore = Math.max(0, 100 - bugs * 8 - security * 10 - opts * 3);
  const mi = entry.complexity?.maintainability_index;
  return mi ? Math.round((rawScore + Math.min(100, mi)) / 2) : rawScore;
}

function buildHealthTrendChartData(historyItems) {
  const files = Array.from(
    new Set(historyItems.map((item) => item.filename || 'untitled'))
  ).sort();
  const sorted = [...historyItems].sort(
    (a, b) => new Date(a.timestamp || 0) - new Date(b.timestamp || 0)
  );

  const chartData = sorted.map((entry) => {
    const filename = entry.filename || 'untitled';
    const row = {
      timestamp: entry.timestamp,
      label: format(new Date(entry.timestamp || Date.now()), 'MMM dd, HH:mm'),
    };
    files.forEach((file) => {
      row[file] = null;
    });
    row[filename] = getHealthScore(entry);
    return row;
  });

  return { chartData, files };
}

export default function History() {
  const navigate = useNavigate();
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [languageFilter, setLanguageFilter] = useState('all');
  const [filenameQuery, setFilenameQuery] = useState('');
  const [compareMode, setCompareMode] = useState(false);
  const [compareSelection, setCompareSelection] = useState([]);
  const [comparison, setComparison] = useState(null);
  const [compareSummary, setCompareSummary] = useState('');
  const [compareLoading, setCompareLoading] = useState(false);
  const [compareSummaryStreaming, setCompareSummaryStreaming] = useState(false);
  const compareAbortRef = useRef(null);

  useEffect(() => {
    fetchHistory();
  }, []);

  const fetchHistory = async () => {
    try {
      const allItems = [];
      let page = 1;
      let totalPages = 1;

      while (page <= totalPages) {
        const response = await axios.get(`${API}/history`, { params: { page } });
        const data = response.data;
        allItems.push(...(data.items || []));
        totalPages = data.total_pages || 1;
        page += 1;
      }

      setHistory(allItems);
    } catch (error) {
      console.error('Failed to fetch history:', error);
      try {
        const localHistory = JSON.parse(localStorage.getItem(LOCAL_HISTORY_KEY) || '[]');
        setHistory(localHistory);
      } catch (localError) {
        console.error('Failed to read local history:', localError);
        setHistory([]);
      }
    } finally {
      setLoading(false);
    }
  };

  const handleReopen = async (item) => {
    if (compareMode) {
      toggleCompareSelection(item);
      return;
    }

    let enriched = item;
    if (!item.full_code && item.id) {
      try {
        const response = await axios.get(`${API}/history/${item.id}`);
        enriched = { ...item, ...response.data };
      } catch (error) {
        console.warn('Could not fetch full analysis detail:', error);
      }
    }

    navigate('/', { state: { reopen: enriched } });
  };

  const toggleCompareSelection = (item) => {
    setCompareSelection((prev) => {
      if (prev.find((p) => p.id === item.id)) {
        return prev.filter((p) => p.id !== item.id);
      }
      if (prev.length >= 2) {
        return [prev[1], item];
      }
      return [...prev, item];
    });
  };

  const runComparison = async () => {
    if (compareSelection.length !== 2) return;
    const sorted = [...compareSelection].sort(
      (a, b) => new Date(a.timestamp || 0) - new Date(b.timestamp || 0)
    );
    const [baseline, current] = sorted;

    setCompareLoading(true);
    setComparison(null);
    setCompareSummary('');
    compareAbortRef.current?.abort();

    try {
      const baselinePayload = baseline.result_snapshot || baseline;
      const currentPayload = current.result_snapshot || current;
      const result = await compareAnalyses(API, baselinePayload, currentPayload);
      setComparison(result);

      setCompareSummaryStreaming(true);
      compareAbortRef.current = await streamCompareSummary(
        API,
        { baseline: baselinePayload, current: currentPayload },
        {
          onChunk: (text) => setCompareSummary((prev) => prev + text),
          onDone: () => setCompareSummaryStreaming(false),
          onError: () => setCompareSummaryStreaming(false),
        }
      );
    } catch (error) {
      console.error('Compare failed:', error);
    } finally {
      setCompareLoading(false);
    }
  };

  const clearComparison = () => {
    compareAbortRef.current?.abort();
    setCompareMode(false);
    setCompareSelection([]);
    setComparison(null);
    setCompareSummary('');
  };

  const availableLanguages = Array.from(
    new Set(history.map((item) => item.language).filter(Boolean))
  ).sort();
  const filteredHistory = history.filter((item) => {
    const languageMatches = languageFilter === 'all' || item.language === languageFilter;
    const filenameMatches = !filenameQuery.trim()
      || (item.filename || '').toLowerCase().includes(filenameQuery.trim().toLowerCase());
    return languageMatches && filenameMatches;
  });
  const { chartData: healthTrendChartData, files: trendFiles } = buildHealthTrendChartData(history);

  const historyTrendById = (() => {
    const byFilename = new Map();
    history.forEach((entry) => {
      const key = entry.filename || 'untitled';
      if (!byFilename.has(key)) byFilename.set(key, []);
      byFilename.get(key).push(entry);
    });

    const trendMap = new Map();
    byFilename.forEach((entries) => {
      const sorted = [...entries].sort((a, b) => new Date(a.timestamp || 0) - new Date(b.timestamp || 0));
      sorted.forEach((entry, index) => {
        const series = sorted.slice(Math.max(0, index - 7), index + 1).map((point, pointIndex) => ({
          i: pointIndex,
          healthScore: getHealthScore(point),
        }));
        trendMap.set(entry.id, series);
      });
    });
    return trendMap;
  })();

  return (
    <div className="min-h-screen bg-background">
      <Navbar />
      
      <div className="grid-bg min-h-[calc(100vh-64px)]">
        <div className="max-w-[1400px] mx-auto p-4 lg:p-6">
          <div className="mb-6">
            <h1 className="text-4xl font-bold tracking-tight mb-2" data-testid="history-title">
              Analysis <span className="text-primary">History</span>
            </h1>
            <p className="text-sm text-muted-foreground">
              Review past runs — compare two scans to see what got worse
            </p>
          </div>

          {comparison && (
            <Card className="p-4 mb-4 border-border/40" data-testid="analysis-comparison">
              <div className="flex items-start justify-between gap-3 mb-3">
                <div className="flex items-center gap-2">
                  <GitCompare className="w-4 h-4 text-primary" />
                  <h2 className="text-sm font-medium">What got worse since last run?</h2>
                </div>
                <Button variant="ghost" size="sm" onClick={clearComparison}>
                  <X className="w-4 h-4" />
                </Button>
              </div>

              <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4 text-sm">
                <div>
                  <p className="text-muted-foreground text-xs">Health delta</p>
                  <p className={`font-mono font-bold ${comparison.health_delta >= 0 ? 'text-primary' : 'text-destructive'}`}>
                    {comparison.health_delta >= 0 ? '+' : ''}{comparison.health_delta}
                  </p>
                </div>
                <div>
                  <p className="text-muted-foreground text-xs">New issues</p>
                  <p className="font-mono font-bold text-destructive">{comparison.new_issues?.length || 0}</p>
                </div>
                <div>
                  <p className="text-muted-foreground text-xs">Resolved</p>
                  <p className="font-mono font-bold text-primary">{comparison.resolved_issues?.length || 0}</p>
                </div>
                <div>
                  <p className="text-muted-foreground text-xs">Status</p>
                  <p className="font-medium">{comparison.got_worse ? 'Regressed' : 'Improved or stable'}</p>
                </div>
              </div>

              {(compareSummary || compareSummaryStreaming) && (
                <div className="rounded p-3 mb-3" style={{ background: 'rgba(120,85,255,0.06)', border: '1px solid rgba(120,85,255,0.2)' }}>
                  <div className="flex items-center gap-2 mb-2">
                    <Brain className="w-4 h-4 text-purple-400" />
                    <span className="text-xs font-mono text-purple-300 uppercase">AI comparison brief</span>
                    {compareSummaryStreaming && <Loader2 className="w-3 h-3 animate-spin text-purple-300" />}
                  </div>
                  <p className="text-sm text-muted-foreground leading-relaxed">{compareSummary}</p>
                </div>
              )}

              {comparison.new_issues?.length > 0 && (
                <div className="mb-3">
                  <p className="text-xs font-mono text-muted-foreground mb-2 uppercase">New since baseline</p>
                  <div className="space-y-2 max-h-40 overflow-y-auto">
                    {comparison.new_issues.slice(0, 6).map((issue, idx) => (
                      <div key={idx} className="text-xs p-2 rounded bg-destructive/10 border border-destructive/20">
                        <span className="font-mono text-muted-foreground">L{issue.line}</span>{' '}
                        <Badge variant="outline" className="ml-1 text-[10px]">{issue.severity}</Badge>{' '}
                        {issue.message}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </Card>
          )}

          {loading ? (
            <div className="text-center py-12">
              <div className="animate-spin w-8 h-8 border-2 border-primary border-t-transparent rounded-full mx-auto"></div>
              <p className="text-sm text-muted-foreground mt-4">Loading history...</p>
            </div>
          ) : history.length === 0 ? (
            <Card className="p-12 border-border/40 border-dashed" data-testid="empty-history">
              <div className="text-center space-y-3">
                <Clock className="w-12 h-12 mx-auto text-muted-foreground" />
                <h3 className="text-xl font-medium">No Analysis Yet</h3>
                <p className="text-sm text-muted-foreground">
                  Your analysis history will appear here once you start analyzing code.
                </p>
              </div>
            </Card>
          ) : (
            <>
              {healthTrendChartData.length > 0 && (
                <Card className="p-4 mb-4 border-border/40" data-testid="history-health-trend-chart">
                  <div className="flex items-center gap-2 mb-3">
                    <TrendingUp className="w-4 h-4 text-primary" />
                    <h2 className="text-sm font-medium">Health score over time</h2>
                  </div>
                  <div className="h-[280px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={healthTrendChartData} margin={{ top: 8, right: 16, left: -8, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(140,140,160,0.15)" />
                        <XAxis
                          dataKey="label"
                          tick={{ fill: 'rgba(140,140,160,1)', fontSize: 11 }}
                          axisLine={{ stroke: 'rgba(140,140,160,0.2)' }}
                          tickLine={{ stroke: 'rgba(140,140,160,0.2)' }}
                          interval="preserveStartEnd"
                        />
                        <YAxis
                          domain={[0, 100]}
                          tick={{ fill: 'rgba(140,140,160,1)', fontSize: 11 }}
                          axisLine={{ stroke: 'rgba(140,140,160,0.2)' }}
                          tickLine={{ stroke: 'rgba(140,140,160,0.2)' }}
                        />
                        <Tooltip
                          contentStyle={{
                            background: 'rgb(12,12,18)',
                            border: '1px solid rgba(160,128,255,0.25)',
                            borderRadius: '6px',
                            color: 'rgb(220,220,235)',
                            fontSize: '12px',
                          }}
                          formatter={(value) => (value == null ? ['—', 'Health score'] : [value, 'Health score'])}
                        />
                        <Legend wrapperStyle={{ fontSize: '12px', color: 'rgba(140,140,160,1)' }} />
                        {trendFiles.map((filename, index) => (
                          <Line
                            key={filename}
                            type="monotone"
                            dataKey={filename}
                            name={filename}
                            stroke={TREND_LINE_COLORS[index % TREND_LINE_COLORS.length]}
                            strokeWidth={2}
                            dot={{ r: 3 }}
                            connectNulls
                            isAnimationActive={false}
                          />
                        ))}
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </Card>
              )}

              <div className="flex flex-col sm:flex-row gap-3 mb-4" data-testid="history-filters">
                <Input
                  value={filenameQuery}
                  onChange={(event) => setFilenameQuery(event.target.value)}
                  placeholder="Search by filename..."
                  className="sm:max-w-sm"
                  data-testid="history-search-filename"
                />
                <Select value={languageFilter} onValueChange={setLanguageFilter}>
                  <SelectTrigger className="w-full sm:w-[220px]" data-testid="history-language-filter">
                    <SelectValue placeholder="Filter language" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All languages</SelectItem>
                    {availableLanguages.map((language) => (
                      <SelectItem key={language} value={language}>
                        {language}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Button
                  variant={compareMode ? 'default' : 'outline'}
                  onClick={() => {
                    if (compareMode) clearComparison();
                    else setCompareMode(true);
                  }}
                  data-testid="compare-mode-toggle"
                >
                  <GitCompare className="w-4 h-4 mr-2" />
                  {compareMode ? 'Cancel compare' : 'Compare runs'}
                </Button>
                {compareMode && compareSelection.length === 2 && (
                  <Button onClick={runComparison} disabled={compareLoading} data-testid="run-comparison">
                    {compareLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : null}
                    Compare selected
                  </Button>
                )}
              </div>
              {compareMode && (
                <p className="text-xs text-muted-foreground mb-3">
                  Select two runs (same filename recommended). Older run becomes baseline.
                  {compareSelection.length > 0 && ` Selected: ${compareSelection.length}/2`}
                </p>
              )}
              {filteredHistory.length === 0 ? (
                <Card className="p-12 border-border/40 border-dashed" data-testid="empty-history-filtered">
                  <div className="text-center space-y-3">
                    <Clock className="w-12 h-12 mx-auto text-muted-foreground" />
                    <h3 className="text-xl font-medium">No Matching Analyses</h3>
                    <p className="text-sm text-muted-foreground">
                      Try a different filename query or language filter.
                    </p>
                  </div>
                </Card>
              ) : (
                <div className="grid gap-4" data-testid="history-list">
                  {filteredHistory.map((item) => (
                <Card
                  key={item.id}
                  className={`p-4 border-border/40 hover:border-primary/50 transition-colors cursor-pointer ${
                    compareSelection.find((p) => p.id === item.id) ? 'border-primary ring-1 ring-primary/30' : ''
                  }`}
                  data-testid={`history-item-${item.id}`}
                  onClick={() => handleReopen(item)}
                >
                  <div className="flex items-start justify-between mb-3">
                    <div className="flex-1">
                      <div className="flex items-center gap-2 mb-1">
                        <h3 className="font-mono font-medium" data-testid="history-item-filename">{item.filename}</h3>
                        <Badge variant="outline" className="text-xs">
                          {item.language}
                        </Badge>
                      </div>
                      <p className="text-xs text-muted-foreground">
                        {format(new Date(item.timestamp || Date.now()), 'MMM dd, yyyy • HH:mm')}
                      </p>
                    </div>
                    <div className="w-20 h-10 mr-2" data-testid="history-item-sparkline">
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart data={historyTrendById.get(item.id) || []}>
                          <Line
                            type="monotone"
                            dataKey="healthScore"
                            stroke="#00ff88"
                            strokeWidth={1.8}
                            dot={false}
                            isAnimationActive={false}
                          />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                    <Badge 
                      className={`${item.total_issues > 10 ? 'bg-destructive/20 text-destructive' : item.total_issues > 5 ? 'bg-yellow-500/20 text-yellow-400' : 'bg-primary/20 text-primary'}`}
                      data-testid="history-item-total-issues"
                    >
                      {item.total_issues} issues
                    </Badge>
                  </div>

                  <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                    <div className="flex items-center gap-2 text-sm">
                      <AlertTriangle className="w-4 h-4 text-destructive" />
                      <span className="text-muted-foreground">{item.bugs.length} bugs</span>
                    </div>
                    <div className="flex items-center gap-2 text-sm">
                      <Shield className="w-4 h-4 text-yellow-500" />
                      <span className="text-muted-foreground">{item.security_issues.length} security</span>
                    </div>
                    <div className="flex items-center gap-2 text-sm">
                      <Zap className="w-4 h-4 text-primary" />
                      <span className="text-muted-foreground">{item.optimizations.length} optimizations</span>
                    </div>
                    {item.complexity && (
                      <div className="flex items-center gap-2 text-sm">
                        <TrendingUp className="w-4 h-4 text-secondary" />
                        <span className="text-muted-foreground">CC: {item.complexity.cyclomatic_complexity}</span>
                      </div>
                    )}
                  </div>

                  {item.code_snippet && (
                    <div className="mt-3 p-2 bg-code-bg rounded-sm">
                      <code className="text-xs text-muted-foreground font-mono">
                        {item.code_snippet.slice(0, 150)}{item.code_snippet.length > 150 ? '...' : ''}
                      </code>
                    </div>
                  )}
                </Card>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}