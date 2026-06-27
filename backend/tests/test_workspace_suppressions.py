from app.models.schemas import BugIssue, CreateSuppressionRequest, StoredSuppression
from app.services.workspace_suppressions import (
    apply_stored_suppressions,
    issue_matches_stored_suppression,
)


def _issue(**kwargs):
    defaults = {
        "line": 4,
        "severity": "medium",
        "category": "bug",
        "message": "Bare except clause",
        "rule_id": "intelliCode:bare-except",
        "source": "intelliCode",
    }
    defaults.update(kwargs)
    return BugIssue(**defaults)


def test_issue_matches_line_and_rule():
    suppression = StoredSuppression(
        workspace_id="default",
        rule_id="bare-except",
        filename="app.py",
        line=4,
    )
    assert issue_matches_stored_suppression(
        _issue(), suppression, filename="app.py", filepath=None
    )


def test_issue_does_not_match_different_line():
    suppression = StoredSuppression(
        workspace_id="default",
        rule_id="bare-except",
        filename="app.py",
        line=9,
    )
    assert not issue_matches_stored_suppression(
        _issue(line=4), suppression, filename="app.py", filepath=None
    )


def test_filepath_suppression_matches_project_scan():
    suppression = StoredSuppression(
        workspace_id="default",
        rule_id="intelliCode:eval-usage",
        filepath="src/utils.py",
        line=12,
    )
    issue = _issue(line=12, rule_id="intelliCode:eval-usage", message="eval usage")
    assert issue_matches_stored_suppression(
        issue, suppression, filename="utils.py", filepath="src/utils.py"
    )


def test_global_rule_suppression_matches_any_file():
    suppression = StoredSuppression(
        workspace_id="default",
        rule_id="loose-equality",
    )
    issue = _issue(line=7, rule_id="intelliCode:loose-equality", message="Use ===")
    assert issue_matches_stored_suppression(
        issue, suppression, filename="other.js", filepath="lib/other.js"
    )


def test_apply_stored_suppressions_filters_bucket():
    stored = [
        StoredSuppression(
            workspace_id="default",
            rule_id="bare-except",
            filename="app.py",
            line=4,
        )
    ]
    bugs = [_issue()]
    opts = []
    security = []

    filtered_bugs, filtered_opts, filtered_sec, audit = apply_stored_suppressions(
        stored,
        filename="app.py",
        filepath=None,
        bugs=bugs,
        optimizations=opts,
        security_issues=security,
    )

    assert filtered_bugs == []
    assert len(audit) == 1
    assert audit[0].source == "stored"
