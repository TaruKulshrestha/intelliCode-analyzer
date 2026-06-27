const SEVERITY_PENALTY = { high: 15, medium: 8, low: 4 };
const CONFIDENCE_WEIGHT = { high: 1.0, medium: 0.7, low: 0.45 };

/** Low-risk patterns safe for bulk auto-apply */
export const SAFE_FIX_RULE_IDS = new Set([
  'intelliCode:bare-except',
  'intelliCode:var-usage',
  'intelliCode:loose-equality',
  'intelliCode:mutable-default-arg',
  'eslint:no-var',
  'eslint:eqeqeq',
]);

const SAFE_MESSAGE_PATTERNS = [
  'bare \'except:',
  'use of \'var\'',
  'use of \'==\'',
  'mutable default argument',
  'no-var',
  'eqeqeq',
];

export const getIndent = (line) => (line.match(/^\s*/) || [''])[0];

export const getCommentPrefix = (language) => (language === 'python' ? '#' : '//');

export const issueKey = (issue) =>
  `${issue.line}|${issue.rule_id || ''}|${issue.message}`;

export const getAllIssues = (result) => [
  ...(result?.bugs || []),
  ...(result?.security_issues || []),
  ...(result?.optimizations || []),
];

export const isSafeFixable = (issue) => {
  if (!issue?.suggestion && !issue?.message) return false;

  const ruleId = (issue.rule_id || '').toLowerCase();
  if (SAFE_FIX_RULE_IDS.has(ruleId)) return true;
  if ([...SAFE_FIX_RULE_IDS].some((id) => ruleId.endsWith(id.split(':')[1]))) return true;

  const text = `${issue.message || ''} ${issue.suggestion || ''}`.toLowerCase();
  return SAFE_MESSAGE_PATTERNS.some((pattern) => text.includes(pattern));
};

/** Mirror backend calculate_health_score for client-side simulation */
export const calculateHealthScore = (bugs, securityIssues, optimizations, complexity) => {
  const allIssues = [...(bugs || []), ...(securityIssues || []), ...(optimizations || [])];
  const issuePenalty = allIssues.reduce((sum, issue) => {
    const sev = SEVERITY_PENALTY[issue.severity] ?? 6;
    const conf = CONFIDENCE_WEIGHT[issue.confidence || 'medium'] ?? 0.7;
    return sum + sev * conf;
  }, 0);
  const issuesScore = Math.max(0, 100 - issuePenalty);

  let complexityScore = 70;
  let maintainabilityScore = 70;

  if (complexity) {
    const cc = Math.max(1, complexity.cyclomatic_complexity ?? 1);
    maintainabilityScore = Math.max(0, Math.min(100, complexity.maintainability_index ?? 70));
    const ccNormalized = Math.min(1, (cc - 1) / 19);
    complexityScore = Math.max(0, 100 - ccNormalized * 100);
  }

  const weighted =
    maintainabilityScore * 0.45 + issuesScore * 0.35 + complexityScore * 0.2;

  return Math.round(Math.max(0, Math.min(100, weighted)) * 10) / 10;
};

export const getHealthScore = (result) => {
  if (!result) return 0;
  if (typeof result.code_health_score === 'number' && !Number.isNaN(result.code_health_score)) {
    return result.code_health_score;
  }
  return calculateHealthScore(
    result.bugs,
    result.security_issues,
    result.optimizations,
    result.complexity
  );
};

export const estimateScoreAfterFixes = (result, issuesToFix) => {
  if (!result || !issuesToFix?.length) return getHealthScore(result);

  const fixKeys = new Set(issuesToFix.map(issueKey));
  const filter = (list) => (list || []).filter((issue) => !fixKeys.has(issueKey(issue)));

  return calculateHealthScore(
    filter(result.bugs),
    filter(result.security_issues),
    filter(result.optimizations),
    result.complexity
  );
};

export const getSafeFixableIssues = (result) => {
  const seen = new Set();
  return getAllIssues(result).filter((issue) => {
    if (!isSafeFixable(issue)) return false;
    const key = issueKey(issue);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
};

export const applyFixToCode = (sourceCode, issue, language) => {
  const lines = sourceCode.split('\n');
  const lineIndex = Math.max(0, Math.min(lines.length - 1, (issue?.line || 1) - 1));
  const originalLine = lines[lineIndex] || '';
  let updatedLine = originalLine;
  let insertedLine = null;

  const suggestionText = `${issue?.message || ''} ${issue?.suggestion || ''}`.toLowerCase();
  const ruleId = (issue?.rule_id || '').toLowerCase();

  if (suggestionText.includes('except:') || ruleId.includes('bare-except')) {
    updatedLine = originalLine.replace(/except\s*:/, 'except Exception:');
  } else if (
    (suggestionText.includes('==') && suggestionText.includes('===')) ||
    ruleId.includes('loose-equality') ||
    ruleId.includes('eqeqeq')
  ) {
    updatedLine = originalLine.replace(/==/g, '===').replace(/====/g, '===');
  } else if (suggestionText.includes("use of 'var'") || ruleId.includes('var-usage') || ruleId.includes('no-var')) {
    updatedLine = originalLine.replace(/\bvar\b/, 'let');
  } else if (suggestionText.includes('innerhtml')) {
    updatedLine = originalLine.replace(/innerHTML/g, 'textContent');
  } else if (suggestionText.includes('hardcoded credentials')) {
    if (language === 'python') {
      updatedLine = originalLine.replace(/=\s*["'][^"']*["']/, '= os.getenv("SECRET_VALUE")');
    } else if (language === 'java') {
      updatedLine = originalLine.replace(/=\s*"[^"]*"/, '= System.getenv("SECRET_VALUE")');
    } else {
      updatedLine = originalLine.replace(/=\s*["'][^"']*["']/, '= process.env.SECRET_VALUE');
    }
  } else if (
    suggestionText.includes('mutable default argument') ||
    ruleId.includes('mutable-default-arg')
  ) {
    updatedLine = originalLine
      .replace(/=\s*\[\s*\]/g, '=None')
      .replace(/=\s*\{\s*\}/g, '=None')
      .replace(/=\s*set\(\s*\)/g, '=None');
    const indent = getIndent(originalLine);
    insertedLine = `${indent}    # TODO: initialize default value inside the function body`;
  } else if (suggestionText.includes('eval')) {
    if (language === 'python') {
      updatedLine = originalLine.replace(/eval\(/g, 'ast.literal_eval(');
    } else {
      const indent = getIndent(originalLine);
      insertedLine = `${indent}// TODO: Replace unsafe eval usage`;
    }
  } else {
    const indent = getIndent(originalLine);
    updatedLine = `${indent}${getCommentPrefix(language)} Suggested fix: ${issue?.suggestion || issue?.message || 'Refactor this line'}`;
  }

  lines[lineIndex] = updatedLine;
  if (insertedLine) {
    lines.splice(lineIndex + 1, 0, insertedLine);
  }

  return lines.join('\n');
};

/** Apply multiple safe fixes; descending line order avoids offset drift */
export const applyAllSafeFixes = (sourceCode, issues, language) => {
  const sorted = [...issues].sort((a, b) => (b.line || 0) - (a.line || 0));
  return sorted.reduce((code, issue) => applyFixToCode(code, issue, language), sourceCode);
};

export const createFocusedDiffPreview = (beforeCode, afterCode, context = 3) => {
  const beforeLines = beforeCode.split('\n');
  const afterLines = afterCode.split('\n');
  const maxLen = Math.max(beforeLines.length, afterLines.length);

  let firstDiff = 0;
  while (firstDiff < maxLen && beforeLines[firstDiff] === afterLines[firstDiff]) {
    firstDiff += 1;
  }

  if (firstDiff === maxLen) {
    return { before: beforeCode, after: afterCode };
  }

  let endBefore = beforeLines.length - 1;
  let endAfter = afterLines.length - 1;
  while (endBefore >= firstDiff && endAfter >= firstDiff && beforeLines[endBefore] === afterLines[endAfter]) {
    endBefore -= 1;
    endAfter -= 1;
  }

  const beforeStart = Math.max(0, firstDiff - context);
  const afterStart = Math.max(0, firstDiff - context);
  const beforeEnd = Math.min(beforeLines.length - 1, endBefore + context);
  const afterEnd = Math.min(afterLines.length - 1, endAfter + context);
  const beforePrefix = beforeStart > 0 ? '// ...\n' : '';
  const afterPrefix = afterStart > 0 ? '// ...\n' : '';
  const beforeSuffix = beforeEnd < beforeLines.length - 1 ? '\n// ...' : '';
  const afterSuffix = afterEnd < afterLines.length - 1 ? '\n// ...' : '';

  return {
    before: `${beforePrefix}${beforeLines.slice(beforeStart, beforeEnd + 1).join('\n')}${beforeSuffix}`,
    after: `${afterPrefix}${afterLines.slice(afterStart, afterEnd + 1).join('\n')}${afterSuffix}`,
  };
};
