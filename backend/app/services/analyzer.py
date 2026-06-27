import ast
import logging
import re
from typing import Dict, List, Optional, Set

import esprima
import javalang
from radon.complexity import cc_visit
from radon.metrics import h_visit, mi_visit

from app.models.schemas import BugIssue, ComplexityMetrics
from app.services.engines import (
    CONFIDENCE_HIGH,
    CONFIDENCE_MEDIUM,
    SOURCE_INTELLICODE,
    merge_buckets,
    run_csharp_engines,
    run_go_engines,
    run_java_engines,
    run_javascript_engines,
    run_python_engines,
)
from app.services.suppressions import apply_suppressions

logger = logging.getLogger(__name__)


class CodeAnalyzer:
    def __init__(self):
        self.supported_languages = ['python', 'javascript', 'java', 'typescript', 'go', 'csharp', 'cpp']

    def _issue(
        self,
        line: int,
        severity: str,
        category: str,
        message: str,
        suggestion: Optional[str] = None,
        *,
        rule_id: str,
        confidence: str = CONFIDENCE_MEDIUM,
        source: str = SOURCE_INTELLICODE,
    ) -> BugIssue:
        return BugIssue(
            line=line,
            severity=severity,
            category=category,
            message=message,
            suggestion=suggestion,
            rule_id=f"{source}:{rule_id}" if source == SOURCE_INTELLICODE else rule_id,
            source=source,
            confidence=confidence,
        )

    def _ast_issue(self, line, severity, category, message, suggestion, rule_id: str) -> BugIssue:
        return self._issue(
            line, severity, category, message, suggestion,
            rule_id=rule_id, confidence=CONFIDENCE_HIGH,
        )

    def _regex_issue(self, line, severity, category, message, suggestion, rule_id: str) -> BugIssue:
        return self._issue(
            line, severity, category, message, suggestion,
            rule_id=rule_id, confidence=CONFIDENCE_MEDIUM,
        )
    
    def analyze(self, code: str, language: str) -> Dict:
        """Main analysis orchestrator"""
        language = language.lower()
        
        if language not in self.supported_languages:
            raise ValueError(f"Language {language} not supported")
        
        bugs = []
        optimizations = []
        security_issues = []
        complexity_metrics = None
        
        try:
            if language == 'python':
                bugs, optimizations, security_issues = self.analyze_python(code)
                complexity_metrics = self.calculate_python_complexity(code)
            elif language in ['javascript', 'typescript']:
                bugs, optimizations, security_issues = self.analyze_javascript(code, language=language)
                complexity_metrics = self.calculate_js_complexity(code)
            elif language == 'java':
                bugs, optimizations, security_issues = self.analyze_java(code)
                complexity_metrics = self.calculate_generic_complexity(code)
            elif language == 'go':
                bugs, optimizations, security_issues = self.analyze_go(code)
                complexity_metrics = self.calculate_generic_complexity(code)
            elif language == 'csharp':
                bugs, optimizations, security_issues = self.analyze_csharp(code)
                complexity_metrics = self.calculate_generic_complexity(code)
            elif language == 'cpp':
                bugs, optimizations, security_issues = self.analyze_cpp(code)
                complexity_metrics = self.calculate_generic_complexity(code)
        except Exception as e:
            logging.error(f"Analysis error: {str(e)}")

        bugs, optimizations, security_issues, suppressions_applied = apply_suppressions(
            code, bugs, optimizations, security_issues
        )

        self.enhance_issue_suggestions(code, language, bugs, optimizations, security_issues)
        
        return {
            'bugs': bugs,
            'optimizations': optimizations,
            'security_issues': security_issues,
            'complexity': complexity_metrics,
            'suppressions_applied': suppressions_applied,
            'code_health_score': self.calculate_health_score(
                bugs=bugs,
                security_issues=security_issues,
                optimizations=optimizations,
                complexity_metrics=complexity_metrics
            )
        }

    def enhance_issue_suggestions(self, code: str, language: str, bugs, optimizations, security_issues):
        """Add richer contextual guidance so suggestions are actionable."""
        code_lines = code.split('\n')
        for issue in [*bugs, *optimizations, *security_issues]:
            line_idx = max(0, min(len(code_lines) - 1, (issue.line or 1) - 1))
            line_context = code_lines[line_idx].strip()[:120]
            if not issue.suggestion:
                issue.suggestion = "Refactor this code to reduce risk and improve readability."
            issue.suggestion = (
                f"{issue.suggestion} Why: {self._reason_from_category(issue.category)} "
                f"Try: {self._example_fix(issue, language)}"
                f"{f' Context: `{line_context}`' if line_context else ''}"
            )

    def _reason_from_category(self, category: str) -> str:
        reasons = {
            "bug": "prevents runtime failures and unexpected behavior.",
            "security": "reduces exploitable attack surface.",
            "optimization": "improves performance and maintainability."
        }
        return reasons.get(category, "improves code quality.")

    def _example_fix(self, issue, language: str) -> str:
        text = f"{issue.message} {issue.suggestion or ''}".lower()
        if "eval" in text and language == "python":
            return "replace eval(...) with ast.literal_eval(...) for trusted parsing."
        if "eval" in text:
            return "replace eval with strict parsers/whitelists."
        if "innerhtml" in text:
            return "use textContent or sanitize input before rendering."
        if "hardcoded credentials" in text:
            return "read secrets from environment variables or secret manager."
        if "var" in text:
            return "use let/const to avoid accidental reassignments."
        if "==" in text and "===" in text:
            return "use strict equality operators to avoid coercion bugs."
        if "nullpointer" in text or "nil" in text:
            return "add null/nil guards before dereferencing values."
        return "apply a small targeted refactor at this line and rerun analysis."

    def calculate_health_score(self, bugs, security_issues, optimizations, complexity_metrics) -> float:
        """Compute a 0-100 overall code health score."""
        all_issues = [*bugs, *security_issues, *optimizations]
        severity_penalty = {"high": 15, "medium": 8, "low": 4}
        confidence_weight = {"high": 1.0, "medium": 0.7, "low": 0.45}
        issue_penalty = sum(
            severity_penalty.get(issue.severity, 6)
            * confidence_weight.get(issue.confidence or CONFIDENCE_MEDIUM, 0.7)
            for issue in all_issues
        )
        issues_score = max(0, 100 - issue_penalty)

        # Use a neutral baseline when complexity metrics are unavailable.
        complexity_score = 70.0
        maintainability_score = 70.0

        if complexity_metrics:
            cc = max(1.0, complexity_metrics.cyclomatic_complexity)
            maintainability_score = max(0.0, min(100.0, complexity_metrics.maintainability_index))

            # Complexity >= 20 is treated as very high complexity.
            cc_normalized = min(1.0, (cc - 1.0) / 19.0)
            complexity_score = max(0.0, 100.0 - (cc_normalized * 100.0))

        weighted = (
            (maintainability_score * 0.45) +
            (issues_score * 0.35) +
            (complexity_score * 0.20)
        )
        return round(max(0.0, min(100.0, weighted)), 1)
    
    def analyze_python(self, code: str):
        """Python-specific analysis using AST"""
        bugs = []
        optimizations = []
        security_issues = []
        
        try:
            tree = ast.parse(code)
            
            # Bug detection patterns
            for node in ast.walk(tree):
                # Detect bare except
                if isinstance(node, ast.ExceptHandler):
                    if node.type is None:
                        bugs.append(self._ast_issue(
                            node.lineno,
                            "medium",
                            "bug",
                            "Bare 'except:' clause detected",
                            "Specify exception type: 'except Exception:'",
                            "bare-except",
                        ))
                
                # Detect mutable default arguments
                if isinstance(node, ast.FunctionDef):
                    for arg in node.args.defaults:
                        if isinstance(arg, (ast.List, ast.Dict, ast.Set)):
                            bugs.append(self._ast_issue(
                                node.lineno,
                                "high",
                                "bug",
                                f"Mutable default argument in function '{node.name}'",
                                "Use None as default and initialize inside function",
                                "mutable-default-arg",
                            ))
                
                # Detect eval usage (security)
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name) and node.func.id == 'eval':
                        security_issues.append(self._ast_issue(
                            node.lineno,
                            "high",
                            "security",
                            "Use of 'eval()' detected - security risk",
                            "Use ast.literal_eval() for safe evaluation",
                            "eval-usage",
                        ))
                    
                    # Detect exec usage
                    if isinstance(node.func, ast.Name) and node.func.id == 'exec':
                        security_issues.append(self._ast_issue(
                            node.lineno,
                            "high",
                            "security",
                            "Use of 'exec()' detected - security risk",
                            "Avoid dynamic code execution",
                            "exec-usage",
                        ))
                
                # Optimization: List comprehensions
                if isinstance(node, ast.For):
                    if isinstance(node.body, list) and len(node.body) == 1:
                        if isinstance(node.body[0], ast.Expr):
                            if isinstance(node.body[0].value, ast.Call):
                                if hasattr(node.body[0].value.func, 'attr') and node.body[0].value.func.attr == 'append':
                                    optimizations.append(self._ast_issue(
                                        node.lineno,
                                        "low",
                                        "optimization",
                                        "Consider using list comprehension",
                                        "Replace for loop with list comprehension for better performance",
                                        "list-comprehension",
                                    ))
            
            # Check for SQL injection patterns
            code_lines = code.split('\n')
            for i, line in enumerate(code_lines, 1):
                if 'execute' in line and ('"' in line or "'" in line):
                    if '%' in line or '.format' in line or 'f"' in line or "f'" in line:
                        security_issues.append(self._regex_issue(
                            i,
                            "high",
                            "security",
                            "Potential SQL injection vulnerability",
                            "Use parameterized queries instead of string formatting",
                            "sql-injection",
                        ))
                
                # Check for hardcoded credentials
                if re.search(r'(password|pwd|secret|api_key|token)\s*=\s*["\']\w+', line, re.IGNORECASE):
                    security_issues.append(self._regex_issue(
                        i,
                        "high",
                        "security",
                        "Hardcoded credentials detected",
                        "Use environment variables or secure vaults",
                        "hardcoded-credentials",
                    ))
        
        except SyntaxError as e:
            bugs.append(self._ast_issue(
                e.lineno or 0,
                "high",
                "bug",
                f"Syntax Error: {str(e)}",
                "Fix syntax errors before analysis",
                "syntax-error",
            ))

        bugs, optimizations, security_issues = merge_buckets(
            bugs, optimizations, security_issues, run_python_engines(code)
        )
        return bugs, optimizations, security_issues
    
    def calculate_python_complexity(self, code: str):
        """Calculate complexity metrics for Python code"""
        try:
            # Cyclomatic complexity
            complexity_results = cc_visit(code)
            avg_complexity = sum(r.complexity for r in complexity_results) / max(len(complexity_results), 1)
            
            # Maintainability index
            mi_results = mi_visit(code, multi=True)
            # Handle case where mi_visit returns float or list
            if isinstance(mi_results, (int, float)):
                avg_mi = mi_results
            elif mi_results:
                avg_mi = sum(mi_results) / max(len(mi_results), 1)
            else:
                avg_mi = 0
            
            # Halstead metrics
            h_results = h_visit(code)
            halstead_metrics = {
                'vocabulary': h_results[0].vocabulary if h_results else 0,
                'length': h_results[0].length if h_results else 0,
                'volume': h_results[0].volume if h_results else 0,
                'difficulty': h_results[0].difficulty if h_results else 0,
                'effort': h_results[0].effort if h_results else 0
            }
            
            # Estimate time complexity
            time_complexity = self.estimate_time_complexity(code)
            
            return ComplexityMetrics(
                cyclomatic_complexity=round(avg_complexity, 2),
                maintainability_index=round(avg_mi, 2),
                estimated_time_complexity=time_complexity,
                halstead_metrics=halstead_metrics
            )
        except Exception as e:
            logging.error(f"Complexity calculation error: {str(e)}")
            return None
    
    def estimate_time_complexity(self, code: str) -> str:
        """Estimate algorithmic time complexity"""
        # Simple heuristic-based estimation
        nested_loops = 0
        loop_depth = 0
        max_depth = 0
        
        try:
            tree = ast.parse(code)
            
            for node in ast.walk(tree):
                if isinstance(node, (ast.For, ast.While)):
                    # Check if it's nested
                    parent = node
                    depth = 0
                    for p in ast.walk(tree):
                        if isinstance(p, (ast.For, ast.While)):
                            for child in ast.walk(p):
                                if child == node and child != p:
                                    depth += 1
                    max_depth = max(max_depth, depth)
            
            # Count recursive calls
            has_recursion = False
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    func_name = node.name
                    for child in ast.walk(node):
                        if isinstance(child, ast.Call):
                            if isinstance(child.func, ast.Name) and child.func.id == func_name:
                                has_recursion = True
            
            if has_recursion:
                return "O(2^n) - Exponential (recursive)"
            elif max_depth >= 3:
                return f"O(n^{max_depth}) - Polynomial"
            elif max_depth == 2:
                return "O(n²) - Quadratic"
            elif max_depth == 1:
                return "O(n) - Linear"
            else:
                return "O(1) - Constant"
        
        except:
            return "Unable to estimate"
    
    def analyze_javascript(self, code: str, *, language: str = "javascript"):
        """JavaScript/TypeScript analysis using esprima and ESLint engines"""
        bugs = []
        optimizations = []
        security_issues = []
        
        try:
            # Parse JavaScript code
            tree = esprima.parseScript(code, {'loc': True, 'tolerant': True})
            
            # Check for common issues
            code_lines = code.split('\n')
            for i, line in enumerate(code_lines, 1):
                # Detect == instead of ===
                if ' == ' in line and ' === ' not in line:
                    bugs.append(self._regex_issue(
                        i,
                        "medium",
                        "bug",
                        "Use of '==' instead of '==='",
                        "Use '===' for strict equality comparison",
                        "loose-equality",
                    ))
                
                # Detect eval usage
                if 'eval(' in line:
                    security_issues.append(self._regex_issue(
                        i,
                        "high",
                        "security",
                        "Use of 'eval()' detected",
                        "Avoid eval() - it's a security risk",
                        "eval-usage",
                    ))
                
                # Detect innerHTML
                if 'innerHTML' in line and ('=' in line):
                    security_issues.append(self._regex_issue(
                        i,
                        "medium",
                        "security",
                        "Direct innerHTML assignment detected",
                        "Use textContent or DOMPurify to prevent XSS",
                        "innerhtml-xss",
                    ))
                
                # Detect var usage
                if re.match(r'^\s*var\s+', line):
                    optimizations.append(self._regex_issue(
                        i,
                        "low",
                        "optimization",
                        "Use of 'var' detected",
                        "Use 'let' or 'const' instead of 'var'",
                        "var-usage",
                    ))
                
                # Check for hardcoded credentials
                if re.search(r'(password|pwd|secret|apiKey|token)\s*[=:]\s*["\']\w+', line, re.IGNORECASE):
                    security_issues.append(self._regex_issue(
                        i,
                        "high",
                        "security",
                        "Hardcoded credentials detected",
                        "Use environment variables",
                        "hardcoded-credentials",
                    ))
        
        except Exception as e:
            bugs.append(self._regex_issue(
                0,
                "high",
                "bug",
                f"Parse Error: {str(e)}",
                "Fix syntax errors",
                "parse-error",
            ))

        bugs, optimizations, security_issues = merge_buckets(
            bugs,
            optimizations,
            security_issues,
            run_javascript_engines(code, language=language),
        )
        return bugs, optimizations, security_issues
    
    def calculate_js_complexity(self, code: str):
        """Calculate complexity metrics for JavaScript code"""
        try:
            # Count functions, loops, conditionals
            func_count = len(re.findall(r'\bfunction\b|=>|\bclass\b', code))
            loop_count = len(re.findall(r'\bfor\b|\bwhile\b|\bdo\b', code))
            cond_count = len(re.findall(r'\bif\b|\bswitch\b|\?', code))
            
            # Estimate complexity
            complexity = 1 + loop_count + cond_count
            
            lines = len([l for l in code.split('\n') if l.strip()])
            mi = max(0, 171 - 5.2 * (complexity / max(func_count, 1)) - 0.23 * lines)
            
            time_complexity = "O(n)" if loop_count > 0 else "O(1)"
            if loop_count > 1:
                time_complexity = "O(n²)"
            
            return ComplexityMetrics(
                cyclomatic_complexity=round(complexity, 2),
                maintainability_index=round(mi, 2),
                estimated_time_complexity=time_complexity,
                halstead_metrics={}
            )
        except:
            return None

    def calculate_generic_complexity(self, code: str):
        """Heuristic complexity for non-Python languages."""
        try:
            lines = [l for l in code.split('\n') if l.strip()]
            cond_count = len(re.findall(r'\bif\b|\belse\s+if\b|\bswitch\b|\bcase\b|\?', code))
            loop_count = len(re.findall(r'\bfor\b|\bwhile\b|\bdo\b|\bforeach\b|\brange\b', code))
            logical_count = len(re.findall(r'&&|\|\|', code))
            complexity = 1 + cond_count + loop_count + logical_count
            mi = max(0, 171 - (0.23 * len(lines)) - (5.2 * (complexity / max(len(lines), 1)) * 10))
            nested = len(re.findall(r'for\s*\([^)]*\)\s*\{[^{}]*for\s*\(', code, re.DOTALL))
            if nested > 0:
                time_complexity = "O(n²)"
            elif loop_count > 0:
                time_complexity = "O(n)"
            else:
                time_complexity = "O(1)"
            return ComplexityMetrics(
                cyclomatic_complexity=round(float(complexity), 2),
                maintainability_index=round(float(min(mi, 100)), 2),
                estimated_time_complexity=time_complexity,
                halstead_metrics={}
            )
        except Exception:
            return None
    
    JAVA_PRIMITIVES = frozenset(
        {'boolean', 'byte', 'char', 'short', 'int', 'long', 'float', 'double', 'void'}
    )

    def _java_line(self, node) -> int:
        if node is not None and getattr(node, 'position', None):
            return node.position.line
        return 0

    def _java_is_reference_type(self, type_node) -> bool:
        if type_node is None:
            return True
        if isinstance(type_node, javalang.tree.BasicType):
            return type_node.name not in self.JAVA_PRIMITIVES
        return isinstance(type_node, javalang.tree.ReferenceType)

    def _java_is_null_literal(self, node) -> bool:
        return isinstance(node, javalang.tree.Literal) and node.value == 'null'

    def _java_member_name(self, expr) -> Optional[str]:
        if isinstance(expr, javalang.tree.MemberReference) and not expr.qualifier:
            return expr.member
        return None

    def _java_invocation_var(self, invocation) -> Optional[str]:
        qualifier = invocation.qualifier
        if isinstance(qualifier, str) and qualifier and '.' not in qualifier:
            return qualifier
        return None

    def _java_nonnull_guard_vars(self, condition) -> Set[str]:
        if not isinstance(condition, javalang.tree.BinaryOperation):
            return set()
        if condition.operator != '!=':
            return set()
        guarded = set()
        if self._java_is_null_literal(condition.operandr):
            name = self._java_member_name(condition.operandl)
            if name:
                guarded.add(name)
        if self._java_is_null_literal(condition.operandl):
            name = self._java_member_name(condition.operandr)
            if name:
                guarded.add(name)
        return guarded

    def _java_null_exit_guard_vars(self, condition, then_statement) -> Set[str]:
        if not isinstance(condition, javalang.tree.BinaryOperation):
            return set()
        if condition.operator != '==':
            return set()
        if not self._java_statement_always_exits(then_statement):
            return set()
        guarded = set()
        if self._java_is_null_literal(condition.operandr):
            name = self._java_member_name(condition.operandl)
            if name:
                guarded.add(name)
        if self._java_is_null_literal(condition.operandl):
            name = self._java_member_name(condition.operandr)
            if name:
                guarded.add(name)
        return guarded

    def _java_statement_always_exits(self, statement) -> bool:
        if statement is None:
            return False
        if isinstance(statement, (javalang.tree.ReturnStatement, javalang.tree.ThrowStatement)):
            return True
        if isinstance(statement, javalang.tree.BlockStatement):
            return any(self._java_statement_always_exits(stmt) for stmt in statement.statements)
        return False

    def _java_register_method_assignment(
        self, unchecked: Dict[str, int], var_name: str, line: int, is_reference: bool
    ) -> None:
        if is_reference and var_name:
            unchecked[var_name] = line

    def _java_process_statements(
        self, statements, unchecked: Dict[str, int], bugs: List[BugIssue]
    ) -> None:
        for statement in statements or []:
            self._java_process_statement(statement, unchecked, bugs)

    def _java_process_statement(
        self, statement, unchecked: Dict[str, int], bugs: List[BugIssue]
    ) -> None:
        if isinstance(statement, javalang.tree.LocalVariableDeclaration):
            if self._java_is_reference_type(statement.type):
                for declarator in statement.declarators:
                    if isinstance(declarator.initializer, javalang.tree.MethodInvocation):
                        self._java_register_method_assignment(
                            unchecked,
                            declarator.name,
                            self._java_line(statement),
                            True,
                        )
            return

        if isinstance(statement, javalang.tree.StatementExpression):
            expression = statement.expression
            if isinstance(expression, javalang.tree.Assignment):
                var_name = self._java_member_name(expression.expressionl)
                if var_name:
                    if isinstance(expression.value, javalang.tree.MethodInvocation):
                        self._java_register_method_assignment(
                            unchecked,
                            var_name,
                            self._java_line(statement),
                            True,
                        )
                    else:
                        unchecked.pop(var_name, None)
            elif isinstance(expression, javalang.tree.MethodInvocation):
                self._java_check_unchecked_invocation(expression, unchecked, bugs)
            return

        if isinstance(statement, javalang.tree.IfStatement):
            nonnull_guard = self._java_nonnull_guard_vars(statement.condition)
            null_exit_guard = self._java_null_exit_guard_vars(
                statement.condition, statement.then_statement
            )

            then_unchecked = {
                name: line for name, line in unchecked.items() if name not in nonnull_guard
            }
            self._java_process_statement(statement.then_statement, then_unchecked, bugs)

            if statement.else_statement is not None:
                else_unchecked = dict(unchecked)
                self._java_process_statement(statement.else_statement, else_unchecked, bugs)

            for var_name in null_exit_guard:
                unchecked.pop(var_name, None)
            return

        if isinstance(statement, javalang.tree.BlockStatement):
            self._java_process_statements(statement.statements, unchecked, bugs)
            return

        loop_body = None
        if isinstance(statement, javalang.tree.ForStatement):
            loop_body = statement.body
        elif isinstance(statement, javalang.tree.WhileStatement):
            loop_body = statement.body
        elif isinstance(statement, javalang.tree.DoStatement):
            loop_body = statement.body
        if loop_body is not None:
            self._java_process_statement(loop_body, dict(unchecked), bugs)
            return

        try_statement = getattr(javalang.tree, 'TryStatement', None)
        if try_statement and isinstance(statement, try_statement):
            for block in statement.block:
                self._java_process_statements(block, dict(unchecked), bugs)
            for catch in statement.catches or []:
                self._java_process_statements(catch.block, dict(unchecked), bugs)
            if statement.finally_block:
                self._java_process_statements(statement.finally_block, dict(unchecked), bugs)
            return

        if isinstance(statement, javalang.tree.MethodInvocation):
            self._java_check_unchecked_invocation(statement, unchecked, bugs)
            return

        for path, node in statement.filter(javalang.tree.MethodInvocation):
            self._java_check_unchecked_invocation(node, unchecked, bugs)

    def _java_check_unchecked_invocation(
        self, invocation, unchecked: Dict[str, int], bugs: List[BugIssue]
    ) -> None:
        var_name = self._java_invocation_var(invocation)
        if var_name and var_name in unchecked:
            bugs.append(self._ast_issue(
                self._java_line(invocation) or unchecked[var_name],
                "low",
                "bug",
                (
                    f"Potential NullPointerException: '{var_name}' may be null "
                    f"(assigned from method call without null check)"
                ),
                "Add a null check before calling methods on this variable",
                "unchecked-nullable-call",
            ))

    def _detect_java_unchecked_nullable_calls(self, tree) -> List[BugIssue]:
        bugs: List[BugIssue] = []
        for path, node in tree.filter(javalang.tree.MethodDeclaration):
            unchecked: Dict[str, int] = {}
            self._java_process_statements(node.body, unchecked, bugs)
        return bugs

    def analyze_java(self, code: str):
        """Java-specific analysis"""
        bugs = []
        optimizations = []
        security_issues = []
        
        try:
            # Parse Java code
            tree = javalang.parse.parse(code)
            bugs.extend(self._detect_java_unchecked_nullable_calls(tree))
            
            # Check for common issues
            code_lines = code.split('\n')
            for i, line in enumerate(code_lines, 1):
                # Check for hardcoded credentials
                if re.search(r'(password|pwd|secret|apiKey)\s*=\s*"\w+', line, re.IGNORECASE):
                    security_issues.append(self._regex_issue(
                        i,
                        "high",
                        "security",
                        "Hardcoded credentials detected",
                        "Use configuration files or environment variables",
                        "hardcoded-credentials",
                    ))
        
        except Exception as e:
            bugs.append(self._regex_issue(
                0,
                "high",
                "bug",
                f"Parse Error: {str(e)}",
                "Fix syntax errors",
                "parse-error",
            ))

        bugs, optimizations, security_issues = merge_buckets(
            bugs, optimizations, security_issues, run_java_engines(code)
        )
        return bugs, optimizations, security_issues

    def analyze_go(self, code: str):
        bugs = []
        optimizations = []
        security_issues = []
        code_lines = code.split('\n')
        for i, line in enumerate(code_lines, 1):
            if 'panic(' in line and 'recover' not in code:
                bugs.append(self._regex_issue(
                    i,
                    "medium",
                    "bug",
                    "panic() used without recover strategy",
                    "Return errors instead of panicking in production code",
                    "panic-without-recover",
                ))
            if ':=' in line and 'err :=' in line:
                next_lines = '\n'.join(code_lines[i:i+3])
                if 'if err != nil' not in next_lines:
                    bugs.append(self._regex_issue(
                        i,
                        "high",
                        "bug",
                        "Error assignment without immediate handling",
                        "Handle `err` right after assignment",
                        "unhandled-error",
                    ))
            if 'fmt.Printf(' in line and '%' not in line and ',' in line:
                optimizations.append(self._regex_issue(
                    i,
                    "low",
                    "optimization",
                    "Printf called without formatting verbs",
                    "Use fmt.Println or add explicit format specifiers",
                    "printf-format",
                ))
            if re.search(r'(password|secret|token|apikey)\s*[:=]\s*"[^"]+"', line, re.IGNORECASE):
                security_issues.append(self._regex_issue(
                    i,
                    "high",
                    "security",
                    "Hardcoded credentials detected",
                    "Move secrets to environment variables or secure config",
                    "hardcoded-credentials",
                ))
        bugs, optimizations, security_issues = merge_buckets(
            bugs, optimizations, security_issues, run_go_engines(code)
        )
        return bugs, optimizations, security_issues

    def analyze_csharp(self, code: str):
        bugs = []
        optimizations = []
        security_issues = []
        code_lines = code.split('\n')
        for i, line in enumerate(code_lines, 1):
            if '.Result' in line or '.Wait()' in line:
                bugs.append(self._regex_issue(
                    i,
                    "medium",
                    "bug",
                    "Blocking async call detected",
                    "Use await to prevent deadlocks and thread starvation",
                    "blocking-async",
                ))
            if 'catch (Exception' in line and 'throw' not in '\n'.join(code_lines[i:i+4]):
                bugs.append(self._regex_issue(
                    i,
                    "medium",
                    "bug",
                    "Broad exception catch without rethrow/logging",
                    "Catch specific exceptions and preserve stack trace",
                    "broad-catch",
                ))
            if 'string +' in line and '"' in line:
                optimizations.append(self._regex_issue(
                    i,
                    "low",
                    "optimization",
                    "Repeated string concatenation candidate",
                    "Use StringBuilder in loops or repeated concatenations",
                    "string-concat",
                ))
            if re.search(r'(password|secret|token|apikey)\s*=\s*"[^"]+"', line, re.IGNORECASE):
                security_issues.append(self._regex_issue(
                    i,
                    "high",
                    "security",
                    "Hardcoded credentials detected",
                    "Use IConfiguration, user-secrets, or environment variables",
                    "hardcoded-credentials",
                ))
        bugs, optimizations, security_issues = merge_buckets(
            bugs, optimizations, security_issues, run_csharp_engines(code)
        )
        return bugs, optimizations, security_issues

    def analyze_cpp(self, code: str):
        bugs = []
        optimizations = []
        security_issues = []
        code_lines = code.split('\n')
        for i, line in enumerate(code_lines, 1):
            if 'new ' in line and 'delete' not in code:
                bugs.append(self._regex_issue(
                    i,
                    "medium",
                    "bug",
                    "Manual heap allocation without visible cleanup",
                    "Prefer smart pointers (std::unique_ptr/std::shared_ptr)",
                    "manual-heap",
                ))
            if re.search(r'\bstrcpy\s*\(|\bsprintf\s*\(', line):
                security_issues.append(self._regex_issue(
                    i,
                    "high",
                    "security",
                    "Unsafe C string API usage detected",
                    "Use bounded alternatives like snprintf/strncpy or std::string",
                    "unsafe-c-string",
                ))
            if 'using namespace std;' in line:
                optimizations.append(self._regex_issue(
                    i,
                    "low",
                    "optimization",
                    "Global namespace import can increase symbol conflicts",
                    "Use explicit std:: qualifiers in headers and core modules",
                    "using-namespace-std",
                ))
            if re.search(r'(password|secret|token|apikey)\s*=\s*"[^"]+"', line, re.IGNORECASE):
                security_issues.append(self._regex_issue(
                    i,
                    "high",
                    "security",
                    "Hardcoded credentials detected",
                    "Load secrets from env/config at runtime",
                    "hardcoded-credentials",
                ))
        return bugs, optimizations, security_issues


analyzer = CodeAnalyzer()
