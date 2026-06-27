import React, { useEffect, useRef, useState } from 'react';

import axios from 'axios';

import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';

import { toast } from 'sonner';

import { API } from '@/App';

import { compareProjects, compareProjectsById } from '@/utils/aiAssist';

import Navbar from '@/components/Navbar';

import { Card } from '@/components/ui/card';

import { Badge } from '@/components/ui/badge';

import { Button } from '@/components/ui/button';

import {

  AlertTriangle,

  ArrowLeft,

  FileCode,

  FolderKanban,

  GitCompare,

  Loader2,

  Package,

  RefreshCw,

  Shield,

  Upload,

  X,

  Zap,

} from 'lucide-react';

import {

  Bar,

  BarChart,

  CartesianGrid,

  Cell,

  Pie,

  PieChart,

  ResponsiveContainer,

  Tooltip,

  XAxis,

  YAxis,

} from 'recharts';

import { format } from 'date-fns';



const LANG_COLORS = {

  python: '#00ff88',

  javascript: '#ffa200',

  typescript: '#4dabf7',

  java: '#ff6565',

  go: '#63e6be',

  csharp: '#a080ff',

  cpp: '#e599f7',

};



const SEVERITY_COLORS = {

  high: '#ff4141',

  medium: '#ffa200',

  low: '#4dabf7',

};



function HealthGauge({ score }) {

  const r = 48;

  const circ = 2 * Math.PI * r;

  const pct = Math.max(0, Math.min(100, Math.round(score)));

  const dash = (pct / 100) * circ;

  const color = pct >= 75 ? '#00ff88' : pct >= 50 ? '#ffa200' : '#ff4141';



  return (

    <div className="flex flex-col items-center">

      <svg width="120" height="120" viewBox="0 0 120 120">

        <circle cx="60" cy="60" r={r} fill="none" stroke="rgba(30,30,42,1)" strokeWidth="8" />

        <circle

          cx="60"

          cy="60"

          r={r}

          fill="none"

          stroke={color}

          strokeWidth="8"

          strokeDasharray={`${dash} ${circ - dash}`}

          strokeDashoffset={circ * 0.25}

          strokeLinecap="round"

          style={{ filter: `drop-shadow(0 0 8px ${color})` }}

        />

        <text x="60" y="56" textAnchor="middle" fontSize="28" fontWeight="700" fill={color} fontFamily="JetBrains Mono">

          {pct}

        </text>

        <text x="60" y="76" textAnchor="middle" fontSize="10" fill="rgba(140,140,160,1)">

          PROJECT HEALTH

        </text>

      </svg>

    </div>

  );

}



function categoryIcon(category) {

  if (category === 'security') return <Shield className="w-4 h-4" />;

  if (category === 'optimization') return <Zap className="w-4 h-4" />;

  if (category === 'dependency') return <Package className="w-4 h-4" />;

  return <AlertTriangle className="w-4 h-4" />;

}



function findFileResult(project, { analysis_id, filepath, filename }) {

  return (project.file_results || []).find(

    (file) =>

      (analysis_id && file.id === analysis_id)

      || (filepath && file.filepath === filepath)

      || (filename && (file.filename === filename || file.filepath?.endsWith(`/${filename}`)))

  );

}



function IssueGroupCard({ group, issueGroupLabel, onOpenOccurrence }) {

  const [expanded, setExpanded] = useState(false);

  const visible = expanded ? group.occurrences : group.occurrences.slice(0, 8);

  const hiddenCount = group.occurrences.length - 8;



  return (

    <div

      className="rounded border border-border/50 p-3 bg-accent/20"

      data-testid={`issue-group-${group.group_key}`}

    >

      <div className="flex flex-wrap items-center gap-2 mb-2">

        <Badge

          variant="outline"

          style={{

            borderColor: `${SEVERITY_COLORS[group.severity] || '#ffa200'}55`,

            color: SEVERITY_COLORS[group.severity] || '#ffa200',

          }}

        >

          {categoryIcon(group.category)}

          <span className="ml-1 capitalize">{group.severity}</span>

        </Badge>

        <span className="font-medium text-sm">{issueGroupLabel(group)}</span>

        <span className="text-xs text-muted-foreground">

          ({group.occurrence_count} occurrence{group.occurrence_count === 1 ? '' : 's'})

        </span>

      </div>

      <div className="flex flex-wrap gap-2">

        {visible.map((occ, idx) => (

          <button

            type="button"

            key={`${occ.filepath}-${occ.line}-${idx}`}

            className="text-xs font-mono px-2 py-1 rounded bg-background/60 text-muted-foreground hover:bg-primary/10 hover:text-primary transition-colors"

            onClick={() => onOpenOccurrence(occ, occ.line)}

            data-testid={`issue-occurrence-${idx}`}

          >

            {occ.filepath.split('/').pop()}:{occ.line}

          </button>

        ))}

        {!expanded && hiddenCount > 0 && (

          <button

            type="button"

            className="text-xs text-primary self-center hover:underline"

            onClick={() => setExpanded(true)}

          >

            +{hiddenCount} more

          </button>

        )}

      </div>

    </div>

  );

}



function ProjectComparisonBanner({

  comparison,

  compareBaseline,

  project,

  onClear,

  onOpenFile,

  onOpenIssue,

}) {

  const newIssueRows = (comparison.file_deltas || [])

    .flatMap((delta) =>

      (delta.new_issues || []).slice(0, 3).map((issue) => ({

        ...issue,

        filepath: delta.filepath,

      }))

    )

    .slice(0, 6);



  return (

    <Card className="p-4 border-border/40" data-testid="project-comparison">

      <div className="flex items-start justify-between gap-3 mb-3">

        <div className="flex items-center gap-2">

          <GitCompare className="w-4 h-4 text-primary" />

          <h2 className="text-sm font-medium">

            Compared to previous run

            {compareBaseline?.timestamp && (

              <span className="text-muted-foreground font-normal">

                {' '}

                · {format(new Date(compareBaseline.timestamp), 'MMM dd, HH:mm')}

              </span>

            )}

          </h2>

        </div>

        <Button variant="ghost" size="sm" onClick={onClear}>

          <X className="w-4 h-4" />

        </Button>

      </div>



      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-4 text-sm">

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

          <p className="text-muted-foreground text-xs">Files compared</p>

          <p className="font-mono font-bold">{comparison.changed_files_count || 0}</p>

        </div>

        <div>

          <p className="text-muted-foreground text-xs">Status</p>

          <p className="font-medium">{comparison.got_worse ? 'Regressed' : 'Improved or stable'}</p>

        </div>

      </div>



      {newIssueRows.length > 0 && (

        <div className="mb-4">

          <p className="text-xs font-mono text-muted-foreground mb-2 uppercase">New since baseline</p>

          <div className="space-y-2 max-h-40 overflow-y-auto">

            {newIssueRows.map((issue, idx) => (

              <button

                type="button"

                key={`${issue.filepath}-${issue.line}-${idx}`}

                className="w-full text-left text-xs p-2 rounded bg-destructive/10 border border-destructive/20 hover:bg-destructive/15 transition-colors"

                onClick={() => onOpenIssue(issue.filepath, issue.line)}

              >

                <span className="font-mono text-muted-foreground">{issue.filepath.split('/').pop()}:L{issue.line}</span>{' '}

                <Badge variant="outline" className="ml-1 text-[10px]">{issue.severity}</Badge>{' '}

                {issue.message}

              </button>

            ))}

          </div>

        </div>

      )}



      {(comparison.file_deltas || []).some((item) => item.new_count || item.resolved_count) && (

        <div className="overflow-x-auto">

          <table className="w-full text-xs">

            <thead>

              <tr className="text-left text-muted-foreground border-b border-border/40">

                <th className="pb-2 pr-4 font-medium">File</th>

                <th className="pb-2 pr-4 font-medium">New</th>

                <th className="pb-2 pr-4 font-medium">Resolved</th>

                <th className="pb-2 font-medium">Health Δ</th>

              </tr>

            </thead>

            <tbody>

              {comparison.file_deltas

                .filter((item) => item.new_count || item.resolved_count)

                .slice(0, 8)

                .map((item) => (

                  <tr

                    key={item.filepath}

                    className="border-b border-border/20 hover:bg-accent/10 cursor-pointer"

                    onClick={() => onOpenFile({ filepath: item.filepath })}

                  >

                    <td className="py-2 pr-4 font-mono max-w-[240px] truncate" title={item.filepath}>

                      {item.filepath}

                    </td>

                    <td className="py-2 pr-4 text-destructive font-mono">{item.new_count}</td>

                    <td className="py-2 pr-4 text-primary font-mono">{item.resolved_count}</td>

                    <td className="py-2 font-mono">

                      {item.health_delta > 0 ? '+' : ''}{item.health_delta}

                    </td>

                  </tr>

                ))}

            </tbody>

          </table>

        </div>

      )}



      {project?.rescan_of && (

        <p className="text-xs text-muted-foreground mt-3">

          Previous scan:{' '}

          <Link to={`/projects/${project.rescan_of}`} className="text-primary hover:underline">

            view baseline

          </Link>

        </p>

      )}

    </Card>

  );

}



export default function ProjectDashboard() {

  const { projectId } = useParams();

  const navigate = useNavigate();

  const location = useLocation();

  const zipInputRef = useRef(null);

  const [project, setProject] = useState(null);

  const [loading, setLoading] = useState(true);

  const [rescanning, setRescanning] = useState(false);

  const [comparing, setComparing] = useState(false);

  const [comparison, setComparison] = useState(location.state?.comparison || null);

  const [compareBaseline, setCompareBaseline] = useState(location.state?.compareBaseline || null);



  const loadComparisonToBaseline = async (currentProject, baselineId, baselineDoc = null) => {

    setComparing(true);

    try {

      let baseline = baselineDoc;

      if (!baseline) {

        const response = await axios.get(`${API}/projects/${baselineId}`);

        baseline = response.data;

      }

      const result = await compareProjectsById(API, baselineId, currentProject.id);

      setCompareBaseline(baseline);

      setComparison(result);

    } catch (error) {

      console.error('Project compare error:', error);

      toast.error(error.message || 'Failed to compare with previous run');

    } finally {

      setComparing(false);

    }

  };



  useEffect(() => {

    const fetchProject = async () => {

      setLoading(true);

      try {

        const response = await axios.get(`${API}/projects/${projectId}`);

        const data = response.data;

        setProject(data);



        const hasRouterComparison = Boolean(location.state?.comparison);

        if (!hasRouterComparison && data.rescan_of && !comparison) {

          await loadComparisonToBaseline(data, data.rescan_of);

        }

      } catch (error) {

        console.error('Project fetch error:', error);

        toast.error(error.response?.data?.detail || 'Failed to load project');

        navigate('/projects');

      } finally {

        setLoading(false);

      }

    };

    fetchProject();

    // eslint-disable-next-line react-hooks/exhaustive-deps

  }, [projectId, navigate]);



  useEffect(() => {

    if (location.state?.comparison) {

      setComparison(location.state.comparison);

      setCompareBaseline(location.state.compareBaseline || null);

    }

  }, [location.state]);



  const openInEditor = (fileResult, focusLine = null) => {

    if (!fileResult) {

      toast.error('File not found in scan results');

      return;

    }

    const payload = {

      ...fileResult,

      project_id: projectId,

      project_name: project?.name,

      result_snapshot: fileResult,

      full_code: fileResult.full_code || fileResult.code_snippet,

    };

    navigate('/', { state: { reopen: payload, focusLine, projectId, projectName: project?.name } });

  };



  const openFileRef = (ref, focusLine = null) => {

    if (!project) return;

    openInEditor(findFileResult(project, ref), focusLine);

  };



  const handleRescan = async () => {

    if (!project) return;

    setRescanning(true);

    try {

      const baseline = project;

      const response = await axios.post(`${API}/projects/${projectId}/rescan`);

      const nextComparison = await compareProjects(API, baseline, response.data);

      setCompareBaseline(baseline);

      setComparison(nextComparison);

      setProject(response.data);

      toast.success('Project re-scanned — comparing to previous run');

      navigate(`/projects/${response.data.id}`, {

        replace: true,

        state: { compareBaseline: baseline, comparison: nextComparison },

      });

    } catch (error) {

      console.error('Project rescan error:', error);

      toast.error(error.response?.data?.detail || 'Re-scan failed');

    } finally {

      setRescanning(false);

    }

  };



  const handleZipRescan = async (file) => {

    if (!file?.name?.toLowerCase().endsWith('.zip')) {

      toast.error('Please upload a .zip archive');

      return;

    }

    setRescanning(true);

    try {

      const baseline = project;

      const formData = new FormData();

      formData.append('file', file);

      const response = await axios.post(`${API}/projects/analyze/zip`, formData, {

        headers: { 'Content-Type': 'multipart/form-data' },

      });

      const nextComparison = await compareProjects(API, baseline, response.data);

      setCompareBaseline(baseline);

      setComparison(nextComparison);

      setProject(response.data);

      toast.success('Project re-scanned — comparing to previous run');

      navigate(`/projects/${response.data.id}`, {

        replace: true,

        state: { compareBaseline: baseline, comparison: nextComparison },

      });

    } catch (error) {

      console.error('Zip rescan error:', error);

      toast.error(error.response?.data?.detail || 'Re-scan failed');

    } finally {

      setRescanning(false);

      if (zipInputRef.current) zipInputRef.current.value = '';

    }

  };



  const clearComparison = () => {

    setComparison(null);

    setCompareBaseline(null);

  };



  if (loading) {

    return (

      <div className="min-h-screen bg-background">

        <Navbar />

        <div className="flex items-center justify-center min-h-[calc(100vh-64px)]">

          <Loader2 className="w-8 h-8 animate-spin text-primary" data-testid="project-loading" />

        </div>

      </div>

    );

  }



  if (!project) return null;



  const langChartData = (project.language_breakdown || []).map((item) => ({

    name: item.language,

    files: item.file_count,

    issues: item.total_issues,

    score: item.avg_health_score,

    fill: LANG_COLORS[item.language] || '#a080ff',

  }));



  const allFiles = (project.file_results || []).map((file) => ({

    analysis_id: file.id,

    filepath: file.filepath || file.filename,

    filename: file.filename,

    language: file.language,

    code_health_score: file.code_health_score,

    total_issues: file.total_issues,

  }));



  const issueGroupLabel = (group) =>

    `${group.message} in ${group.file_count} file${group.file_count === 1 ? '' : 's'}`;



  const dependencyIssues = project.dependency_issues || [];

  const codeIssueGroups = (project.issue_groups || []).filter((g) => g.category !== 'dependency');

  const scanMeta = project.dependency_scan;



  return (

    <div className="min-h-screen bg-background">

      <Navbar />



      <div className="grid-bg min-h-[calc(100vh-64px)]">

        <div className="max-w-[1400px] mx-auto p-4 lg:p-6 space-y-6">

          <div className="flex flex-wrap items-start justify-between gap-4">

            <div>

              <Link to="/projects">

                <Button variant="ghost" size="sm" className="mb-2 -ml-2" data-testid="back-to-projects">

                  <ArrowLeft className="mr-2 h-4 w-4" />

                  New project scan

                </Button>

              </Link>

              <h1 className="text-3xl font-bold tracking-tight" data-testid="project-title">

                {project.name}

              </h1>

              <p className="text-sm text-muted-foreground mt-1">

                {project.source_type === 'github' ? 'GitHub' : 'Zip'} scan

                {project.timestamp && ` · ${format(new Date(project.timestamp), 'MMM dd, yyyy HH:mm')}`}

                {project.total_files_skipped > 0 && ` · ${project.total_files_skipped} files skipped`}

                {project.rescan_of && (

                  <>

                    {' '}

                    ·{' '}

                    <Link to={`/projects/${project.rescan_of}`} className="text-primary hover:underline">

                      re-scan of previous

                    </Link>

                  </>

                )}

              </p>

            </div>

            <div className="flex flex-col items-end gap-3">

              <HealthGauge score={project.aggregate_health_score} />

              <div className="flex flex-wrap gap-2 justify-end">

                {project.rescan_of && !comparison && (

                  <Button

                    variant="outline"

                    size="sm"

                    disabled={comparing}

                    onClick={() => loadComparisonToBaseline(project, project.rescan_of)}

                    data-testid="compare-previous-run"

                  >

                    {comparing ? (

                      <Loader2 className="mr-2 h-4 w-4 animate-spin" />

                    ) : (

                      <GitCompare className="mr-2 h-4 w-4" />

                    )}

                    Compare to previous

                  </Button>

                )}

                {project.source_type === 'github' ? (

                  <Button

                    variant="outline"

                    size="sm"

                    disabled={rescanning}

                    onClick={handleRescan}

                    data-testid="rescan-project"

                  >

                    {rescanning ? (

                      <>

                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />

                        Re-scanning…

                      </>

                    ) : (

                      <>

                        <RefreshCw className="mr-2 h-4 w-4" />

                        Re-scan project

                      </>

                    )}

                  </Button>

                ) : (

                  <>

                    <input

                      ref={zipInputRef}

                      type="file"

                      accept=".zip"

                      className="hidden"

                      data-testid="rescan-zip-input"

                      onChange={(e) => {

                        const file = e.target.files?.[0];

                        if (file) handleZipRescan(file);

                      }}

                    />

                    <Button

                      variant="outline"

                      size="sm"

                      disabled={rescanning}

                      onClick={() => zipInputRef.current?.click()}

                      data-testid="rescan-project"

                    >

                      {rescanning ? (

                        <>

                          <Loader2 className="mr-2 h-4 w-4 animate-spin" />

                          Re-scanning…

                        </>

                      ) : (

                        <>

                          <Upload className="mr-2 h-4 w-4" />

                          Re-upload & scan

                        </>

                      )}

                    </Button>

                  </>

                )}

              </div>

            </div>

          </div>



          {(comparison || comparing) && (

            comparing ? (

              <Card className="p-4 border-border/40 flex items-center gap-2 text-sm text-muted-foreground">

                <Loader2 className="w-4 h-4 animate-spin" />

                Comparing to previous run…

              </Card>

            ) : (

              <ProjectComparisonBanner

                comparison={comparison}

                compareBaseline={compareBaseline}

                project={project}

                onClear={clearComparison}

                onOpenFile={openFileRef}

                onOpenIssue={(filepath, line) => openFileRef({ filepath }, line)}

              />

            )

          )}



          <div className="grid grid-cols-2 md:grid-cols-5 gap-3" data-testid="project-stats">

            <Card className="p-4 border-border/40">

              <p className="text-xs text-muted-foreground">Files analyzed</p>

              <p className="text-2xl font-bold font-mono text-primary">{project.total_files_analyzed}</p>

            </Card>

            <Card className="p-4 border-border/40">

              <p className="text-xs text-muted-foreground">Total issues</p>

              <p className="text-2xl font-bold font-mono text-[#ff6565]">{project.total_issues}</p>

            </Card>

            <Card className="p-4 border-border/40" data-testid="dependencies-stat">

              <p className="text-xs text-muted-foreground flex items-center gap-1">

                <Package className="w-3 h-3" />

                Dependencies

              </p>

              <p className="text-2xl font-bold font-mono text-[#a080ff]">{project.dependencies_count || 0}</p>

            </Card>

            <Card className="p-4 border-border/40">

              <p className="text-xs text-muted-foreground">Languages</p>

              <p className="text-2xl font-bold font-mono">{project.language_breakdown?.length || 0}</p>

            </Card>

            <Card className="p-4 border-border/40">

              <p className="text-xs text-muted-foreground">Cross-file patterns</p>

              <p className="text-2xl font-bold font-mono">{codeIssueGroups.length}</p>

            </Card>

          </div>



          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">

            <Card className="p-4 border-border/40" data-testid="language-breakdown">

              <h2 className="text-lg font-semibold mb-4 flex items-center gap-2">

                <FolderKanban className="w-5 h-5 text-primary" />

                Language breakdown

              </h2>

              {langChartData.length ? (

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-center">

                  <ResponsiveContainer width="100%" height={200}>

                    <PieChart>

                      <Pie data={langChartData} dataKey="files" nameKey="name" cx="50%" cy="50%" innerRadius={45} outerRadius={75} paddingAngle={2}>

                        {langChartData.map((entry) => (

                          <Cell key={entry.name} fill={entry.fill} />

                        ))}

                      </Pie>

                      <Tooltip

                        contentStyle={{ background: '#12121a', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 6 }}

                        formatter={(value, name) => [value, `${name} files`]}

                      />

                    </PieChart>

                  </ResponsiveContainer>

                  <div className="space-y-2">

                    {langChartData.map((lang) => (

                      <div key={lang.name} className="flex items-center justify-between text-sm">

                        <div className="flex items-center gap-2">

                          <span className="w-2 h-2 rounded-full" style={{ background: lang.fill }} />

                          <span className="capitalize">{lang.name}</span>

                          <span className="text-muted-foreground">({lang.files})</span>

                        </div>

                        <span className="font-mono text-xs" style={{ color: lang.score >= 75 ? '#00ff88' : lang.score >= 50 ? '#ffa200' : '#ff4141' }}>

                          {Math.round(lang.score)}

                        </span>

                      </div>

                    ))}

                  </div>

                </div>

              ) : (

                <p className="text-sm text-muted-foreground">No language data</p>

              )}

            </Card>



            <Card className="p-4 border-border/40" data-testid="worst-files">

              <h2 className="text-lg font-semibold mb-4 flex items-center gap-2">

                <FileCode className="w-5 h-5 text-[#ff6565]" />

                Worst files

              </h2>

              {project.worst_files?.length ? (

                <>

                  <p className="text-xs text-muted-foreground mb-2">Click a bar or row to open the file in the editor.</p>

                  <ResponsiveContainer width="100%" height={220}>

                    <BarChart

                      data={project.worst_files.slice(0, 8)}

                      layout="vertical"

                      margin={{ left: 8, right: 16 }}

                    >

                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />

                      <XAxis type="number" domain={[0, 100]} tick={{ fill: 'rgba(140,140,160,1)', fontSize: 11 }} />

                      <YAxis

                        type="category"

                        dataKey="filename"

                        width={120}

                        tick={{ fill: 'rgba(200,200,215,1)', fontSize: 10 }}

                        tickFormatter={(v) => (v.length > 18 ? `${v.slice(0, 16)}…` : v)}

                      />

                      <Tooltip

                        contentStyle={{ background: '#12121a', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 6 }}

                        formatter={(value) => [`${value}`, 'Health score']}

                      />

                      <Bar

                        dataKey="code_health_score"

                        fill="#ff6565"

                        radius={[0, 4, 4, 0]}

                        style={{ cursor: 'pointer' }}

                        onClick={(bar) => {

                          if (bar?.payload) openFileRef(bar.payload);

                        }}

                      />

                    </BarChart>

                  </ResponsiveContainer>

                  <div className="mt-3 space-y-1">

                    {project.worst_files.slice(0, 8).map((entry) => (

                      <button

                        type="button"

                        key={entry.analysis_id}

                        className="w-full flex items-center justify-between text-xs px-2 py-1.5 rounded hover:bg-accent/20 transition-colors text-left"

                        onClick={() => openFileRef(entry)}

                        data-testid={`worst-file-row-${entry.analysis_id}`}

                      >

                        <span className="font-mono truncate max-w-[70%]" title={entry.filepath}>

                          {entry.filename}

                        </span>

                        <span className="font-mono text-[#ff6565]">{Math.round(entry.code_health_score)}</span>

                      </button>

                    ))}

                  </div>

                </>

              ) : (

                <p className="text-sm text-muted-foreground">No file results</p>

              )}

            </Card>

          </div>



          <Card className="p-4 border-border/40" data-testid="dependency-issues">

            <h2 className="text-lg font-semibold mb-2 flex items-center gap-2">

              <Package className="w-5 h-5 text-[#a080ff]" />

              Dependencies

            </h2>

            {scanMeta?.enabled === false ? (

              <p className="text-sm text-muted-foreground">Dependency scanning is disabled.</p>

            ) : dependencyIssues.length ? (

              <>

                {scanMeta?.tools_used?.length > 0 && (

                  <p className="text-xs text-muted-foreground mb-3">

                    Scanned via {scanMeta.tools_used.join(', ')}

                    {scanMeta.manifests_scanned?.length > 0 &&

                      ` · ${scanMeta.manifests_scanned.length} manifest${scanMeta.manifests_scanned.length === 1 ? '' : 's'}`}

                  </p>

                )}

                <div className="space-y-3">

                  {dependencyIssues.map((issue, idx) => (

                    <div

                      key={`${issue.rule_id || issue.message}-${idx}`}

                      className="rounded border border-border/50 p-3 bg-accent/20"

                      data-testid={`dependency-issue-${idx}`}

                    >

                      <div className="flex flex-wrap items-center gap-2 mb-1">

                        <Badge

                          variant="outline"

                          style={{

                            borderColor: `${SEVERITY_COLORS[issue.severity] || '#ffa200'}55`,

                            color: SEVERITY_COLORS[issue.severity] || '#ffa200',

                          }}

                        >

                          {categoryIcon('dependency')}

                          <span className="ml-1 capitalize">{issue.severity}</span>

                        </Badge>

                        {issue.source && (

                          <span className="text-xs font-mono text-muted-foreground">{issue.source}</span>

                        )}

                      </div>

                      <p className="text-sm">{issue.message}</p>

                      {issue.suggestion && (

                        <p className="text-xs text-muted-foreground mt-1">{issue.suggestion}</p>

                      )}

                    </div>

                  ))}

                </div>

              </>

            ) : (

              <p className="text-sm text-muted-foreground">

                {scanMeta?.manifests_scanned?.length

                  ? 'No known vulnerabilities in scanned manifests.'

                  : 'No dependency manifests found (requirements.txt, package.json, lockfiles, or docker-compose).'}

                {scanMeta?.tools_skipped?.length > 0 &&

                  ` Tools not available: ${scanMeta.tools_skipped.join(', ')}.`}

              </p>

            )}

          </Card>



          <Card className="p-4 border-border/40" data-testid="issue-groups">

            <h2 className="text-lg font-semibold mb-1">Cross-file issue groups</h2>

            <p className="text-xs text-muted-foreground mb-4">Click an occurrence to jump to that file and line in the editor.</p>

            {codeIssueGroups.length ? (

              <div className="space-y-3">

                {codeIssueGroups.map((group) => (

                  <IssueGroupCard

                    key={`${group.category}-${group.group_key}`}

                    group={group}

                    issueGroupLabel={issueGroupLabel}

                    onOpenOccurrence={openFileRef}

                  />

                ))}

              </div>

            ) : (

              <p className="text-sm text-muted-foreground">No recurring patterns detected across files.</p>

            )}

          </Card>



          <Card className="p-4 border-border/40" data-testid="all-files">

            <h2 className="text-lg font-semibold mb-1">All analyzed files</h2>

            <p className="text-xs text-muted-foreground mb-4">Click a row to open the file in the editor.</p>

            <div className="overflow-x-auto">

              <table className="w-full text-sm">

                <thead>

                  <tr className="text-left text-muted-foreground border-b border-border/40">

                    <th className="pb-2 pr-4 font-medium">File</th>

                    <th className="pb-2 pr-4 font-medium">Language</th>

                    <th className="pb-2 pr-4 font-medium">Health</th>

                    <th className="pb-2 font-medium">Issues</th>

                  </tr>

                </thead>

                <tbody>

                  {allFiles

                    .slice()

                    .sort((a, b) => a.filepath.localeCompare(b.filepath))

                    .map((file) => (

                      <tr

                        key={file.analysis_id}

                        className="border-b border-border/20 hover:bg-accent/10 cursor-pointer"

                        onClick={() => openFileRef(file)}

                        data-testid={`file-row-${file.analysis_id}`}

                      >

                        <td className="py-2 pr-4 font-mono text-xs max-w-[280px] truncate" title={file.filepath}>

                          {file.filepath}

                        </td>

                        <td className="py-2 pr-4 capitalize">{file.language}</td>

                        <td className="py-2 pr-4">

                          <span

                            className="font-mono"

                            style={{

                              color: file.code_health_score >= 75 ? '#00ff88' : file.code_health_score >= 50 ? '#ffa200' : '#ff4141',

                            }}

                          >

                            {Math.round(file.code_health_score)}

                          </span>

                        </td>

                        <td className="py-2 text-muted-foreground">{file.total_issues}</td>

                      </tr>

                    ))}

                </tbody>

              </table>

            </div>

          </Card>

        </div>

      </div>

    </div>

  );

}

