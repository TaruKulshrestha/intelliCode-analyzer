import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class SuppressionAuditEntry(BaseModel):
    line: int
    rule_id: str
    raw_comment: str
    source: Optional[str] = "inline"


class CreateSuppressionRequest(BaseModel):
    rule_id: str
    filename: Optional[str] = None
    filepath: Optional[str] = None
    line: Optional[int] = None
    message: Optional[str] = None
    category: Optional[str] = None
    note: Optional[str] = None
    reason: str = "false_positive"


class StoredSuppression(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    workspace_id: str
    rule_id: str
    filename: Optional[str] = None
    filepath: Optional[str] = None
    line: Optional[int] = None
    message: Optional[str] = None
    category: Optional[str] = None
    note: Optional[str] = None
    reason: str = "false_positive"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SuppressionListResponse(BaseModel):
    items: List[StoredSuppression]
    total: int


class SuppressionRuleStat(BaseModel):
    rule_id: str
    count: int
    reason: str


class SuppressionAnalytics(BaseModel):
    total: int
    top_rules: List[SuppressionRuleStat] = []


class CodeAnalysisRequest(BaseModel):
    code: str
    language: str
    filename: Optional[str] = "untitled"
    store_code: bool = False


class BugIssue(BaseModel):
    line: int
    severity: str
    category: str
    message: str
    suggestion: Optional[str] = None
    rule_id: Optional[str] = None
    source: Optional[str] = None
    confidence: Optional[str] = None


class SummaryRequest(BaseModel):
    code: str
    language: str
    analysis_id: Optional[str] = None
    bugs: List[BugIssue] = []
    security_issues: List[BugIssue] = []
    optimizations: List[BugIssue] = []
    provider: Optional[str] = None


class IssueAssistRequest(BaseModel):
    code: str
    language: str
    issue: BugIssue
    junior_mode: bool = False
    provider: Optional[str] = None


class IssuePatchRequest(BaseModel):
    code: str
    language: str
    issue: BugIssue
    provider: Optional[str] = None


class RecheckMetrics(BaseModel):
    code_health_score: float
    total_issues: int
    bugs_count: int
    security_count: int
    optimizations_count: int


class IssuePatchResponse(BaseModel):
    patched_code: str
    explanation: str
    issue_resolved: bool
    recheck: RecheckMetrics
    issues_before: int
    issues_after: int
    provider: str
    error: Optional[str] = None


class LLMProviderInfo(BaseModel):
    id: str
    name: str
    configured: bool
    model: Optional[str] = None
    active: bool = False


class ComplexityMetrics(BaseModel):
    cyclomatic_complexity: float
    maintainability_index: float
    estimated_time_complexity: str
    halstead_metrics: Dict[str, Any]


class AnalysisResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    workspace_id: Optional[str] = None
    filename: str
    filepath: Optional[str] = None
    language: str
    code_snippet: str
    full_code: Optional[str] = None
    bugs: List[BugIssue]
    optimizations: List[BugIssue]
    security_issues: List[BugIssue]
    complexity: Optional[ComplexityMetrics] = None
    code_health_score: float = 0
    ai_summary: Optional[str] = None
    suppressions_applied: List[SuppressionAuditEntry] = []
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    total_issues: int = 0


class CompareAnalysesRequest(BaseModel):
    baseline: AnalysisResult
    current: AnalysisResult
    include_ai_summary: bool = True
    provider: Optional[str] = None


class AnalysisComparison(BaseModel):
    baseline_id: Optional[str] = None
    current_id: Optional[str] = None
    baseline_score: float
    current_score: float
    health_delta: float
    got_worse: bool
    baseline_counts: Dict[str, int]
    current_counts: Dict[str, int]
    category_deltas: Dict[str, int]
    new_issues: List[BugIssue] = []
    resolved_issues: List[BugIssue] = []
    worsened_issues: List[Dict[str, Any]] = []
    ai_summary: Optional[str] = None


class HistoryPageResponse(BaseModel):
    items: List[AnalysisResult]
    page: int
    page_size: int
    total: int
    total_pages: int


class IssueOccurrence(BaseModel):
    filepath: str
    analysis_id: str
    line: int
    severity: str


class IssueGroup(BaseModel):
    group_key: str
    category: str
    message: str
    severity: str
    file_count: int
    occurrence_count: int
    occurrences: List[IssueOccurrence]


class FileAnalysisSummary(BaseModel):
    analysis_id: str
    filepath: str
    filename: str
    language: str
    code_health_score: float
    total_issues: int
    bugs_count: int
    security_count: int
    optimizations_count: int


class LanguageBreakdown(BaseModel):
    language: str
    file_count: int
    avg_health_score: float
    total_issues: int


class DependencyScanMeta(BaseModel):
    enabled: bool = True
    manifests_scanned: List[str] = []
    tools_used: List[str] = []
    tools_skipped: List[str] = []


class FileIssueDelta(BaseModel):
    filepath: str
    baseline_score: Optional[float] = None
    current_score: Optional[float] = None
    health_delta: float = 0
    new_issues: List[BugIssue] = []
    resolved_issues: List[BugIssue] = []
    new_count: int = 0
    resolved_count: int = 0


class ProjectComparison(BaseModel):
    baseline_id: Optional[str] = None
    current_id: Optional[str] = None
    baseline_score: float
    current_score: float
    health_delta: float
    got_worse: bool
    baseline_counts: Dict[str, int]
    current_counts: Dict[str, int]
    category_deltas: Dict[str, int]
    new_issues: List[BugIssue] = []
    resolved_issues: List[BugIssue] = []
    file_deltas: List[FileIssueDelta] = []
    changed_files_count: int = 0


class ProjectAnalysisResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    source_type: str
    source_url: Optional[str] = None
    rescan_of: Optional[str] = None
    aggregate_health_score: float = 0
    total_files_analyzed: int = 0
    total_files_skipped: int = 0
    total_issues: int = 0
    language_breakdown: List[LanguageBreakdown] = []
    worst_files: List[FileAnalysisSummary] = []
    issue_groups: List[IssueGroup] = []
    dependency_issues: List[BugIssue] = []
    dependencies_count: int = 0
    dependency_scan: Optional[DependencyScanMeta] = None
    file_results: List[AnalysisResult] = []
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CompareProjectsRequest(BaseModel):
    baseline: ProjectAnalysisResult
    current: ProjectAnalysisResult


class CompareProjectsByIdRequest(BaseModel):
    baseline_id: str
    current_id: str


class GitHubProjectRequest(BaseModel):
    url: str


class ProjectHistoryPageResponse(BaseModel):
    items: List[ProjectAnalysisResult]
    page: int
    page_size: int
    total: int
    total_pages: int
