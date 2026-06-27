import pytest

from app.services.suppressions import parse_suppressions
from app.services.analyzer import CodeAnalyzer
from tests.helpers import all_issues, has_rule, load_fixture


class TestSuppressions:
    def test_parse_ignore_comment(self):
        code = "except:  # intellicode: ignore bare-except\n    pass"
        parsed = parse_suppressions(code)
        assert 1 in parsed
        assert "bare-except" in parsed[1]

    def test_suppression_filters_matching_issue(self):
        analyzer = CodeAnalyzer()
        code = load_fixture("python", "suppressed_bare_except.py")
        result = analyzer.analyze(code, "python")
        assert not has_rule(all_issues(result), "bare-except")
        assert result["suppressions_applied"]
        assert result["suppressions_applied"][0].rule_id


class TestCodeAnalyzerPerLanguage:
    @pytest.mark.parametrize(
        "language,fixture,expected_rule",
        [
            ("python", "bare_except.py", "bare-except"),
            ("python", "hardcoded_creds.py", "hardcoded-credentials"),
            ("javascript", "loose_equality.js", "loose-equality"),
            ("typescript", "hardcoded_creds.ts", "hardcoded-credentials"),
            ("java", "hardcoded_creds.java", "hardcoded-credentials"),
            ("go", "panic_without_recover.go", "panic-without-recover"),
            ("csharp", "blocking_async.cs", "blocking-async"),
            ("cpp", "unsafe_c_string.cpp", "unsafe-c-string"),
        ],
    )
    def test_fixture_triggers_expected_rule(self, language, fixture, expected_rule):
        code = load_fixture(language, fixture)
        result = CodeAnalyzer().analyze(code, language)
        assert has_rule(all_issues(result), expected_rule), (
            f"Expected rule {expected_rule} in {language}/{fixture}, "
            f"got {[i.rule_id for i in all_issues(result)]}"
        )

    def test_unsupported_language_raises(self):
        with pytest.raises(ValueError, match="not supported"):
            CodeAnalyzer().analyze("print(1)", "ruby")

    def test_health_score_is_bounded(self):
        code = load_fixture("python", "hardcoded_creds.py")
        result = CodeAnalyzer().analyze(code, "python")
        score = result["code_health_score"]
        assert 0 <= score <= 100
