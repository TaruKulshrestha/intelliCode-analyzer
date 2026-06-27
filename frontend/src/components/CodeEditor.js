import React, { useEffect, useRef } from 'react';
import CodeMirror from '@uiw/react-codemirror';
import { EditorView } from '@codemirror/view';
import { python } from '@codemirror/lang-python';
import { javascript } from '@codemirror/lang-javascript';
import { java } from '@codemirror/lang-java';
import { oneDark } from '@codemirror/theme-one-dark';

const getLanguageExtension = (language) => {
  switch (language.toLowerCase()) {
    case 'python':
      return [python()];
    case 'javascript':
    case 'typescript':
      return [javascript({ jsx: true, typescript: language === 'typescript' })];
    case 'java':
      return [java()];
    default:
      return [];
  }
};

const DiffPane = ({ title, value, language }) => (
  <div className="flex-1 min-w-0">
    <div className="px-3 py-2 text-xs font-medium border-b border-border bg-accent/40">{title}</div>
    <CodeMirror
      value={value}
      height="520px"
      theme={oneDark}
      extensions={getLanguageExtension(language)}
      editable={false}
      basicSetup={{
        lineNumbers: true,
        highlightActiveLineGutter: false,
        highlightActiveLine: false,
        foldGutter: true,
      }}
      className="text-sm"
    />
  </div>
);

export default function CodeEditor({ value, onChange, language, diffPreview, onApplyDiff, onCloseDiff, onAnalyze, scrollToLine }) {
  const editorViewRef = useRef(null);

  useEffect(() => {
    const view = editorViewRef.current;
    if (!view || !scrollToLine || scrollToLine < 1) return;
    const lineNumber = Math.min(scrollToLine, view.state.doc.lines);
    const line = view.state.doc.line(lineNumber);
    view.dispatch({
      effects: EditorView.scrollIntoView(line.from, { y: 'center' }),
      selection: { anchor: line.from },
    });
  }, [scrollToLine, value]);

  if (diffPreview) {
    return (
      <div className="h-[600px] overflow-auto" data-testid="code-editor-diff">
        <div className="border-b border-border bg-accent/40 px-3 py-2 flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs font-semibold text-foreground">
              {diffPreview.isAiPatch ? 'AI Patch Preview (static re-checked)' : 'Suggestion Diff View'}
            </p>
            <p className="text-xs text-muted-foreground mt-0.5 truncate">{diffPreview.message}</p>
            {diffPreview.isAiPatch && diffPreview.aiExplanation && (
              <p className="text-xs mt-1 text-purple-300">{diffPreview.aiExplanation}</p>
            )}
            {diffPreview.isAiPatch && diffPreview.recheck && (
              <p className="text-xs mt-1 font-mono" style={{ color: diffPreview.issueResolved ? '#00ff88' : '#ffa200' }}>
                Static re-check: {diffPreview.recheck.total_issues} issues
                {diffPreview.issueResolved ? ' · flagged issue cleared' : ' · issue may remain'}
              </p>
            )}
            {diffPreview.projectedDelta > 0 && (
              <p
                className="text-xs mt-1"
                style={{ color: '#00ff88', fontFamily: 'JetBrains Mono' }}
                data-testid="diff-projected-score"
              >
                Estimated score lift: ~{diffPreview.projectedDelta} point{diffPreview.projectedDelta !== 1 ? 's' : ''}
                {diffPreview.isSafe && (
                  <span className="ml-2 opacity-75">· safe fix</span>
                )}
              </p>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onApplyDiff}
              className="text-xs px-2 py-1 rounded-sm bg-primary text-primary-foreground hover:bg-primary/90 transition-colors"
              data-testid="apply-suggestion"
            >
              Apply & Re-score
            </button>
            <button
              type="button"
              onClick={onCloseDiff}
              className="text-xs px-2 py-1 rounded-sm border border-border hover:bg-accent/60 transition-colors"
              data-testid="close-suggestion-diff"
            >
              Close
            </button>
          </div>
        </div>
        <div className="grid grid-cols-1 xl:grid-cols-2">
          <DiffPane title="Before" value={diffPreview.before} language={language} />
          <DiffPane title="After" value={diffPreview.after} language={language} />
        </div>
      </div>
    );
  }

  return (
    <div className="h-[600px] overflow-auto" data-testid="code-editor">
      <CodeMirror
        value={value}
        height="600px"
        theme={oneDark}
        extensions={getLanguageExtension(language)}
        onChange={onChange}
        onCreateEditor={(view) => {
          editorViewRef.current = view;
        }}
        onKeyDown={(event) => {
          if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') { event.preventDefault(); onAnalyze?.(); }
        }}
        basicSetup={{
          lineNumbers: true,
          highlightActiveLineGutter: true,
          highlightActiveLine: true,
          foldGutter: true,
          dropCursor: true,
          allowMultipleSelections: true,
          indentOnInput: true,
          bracketMatching: true,
          closeBrackets: true,
          autocompletion: true,
          rectangularSelection: true,
          crosshairCursor: true,
          highlightSelectionMatches: true,
          closeBracketsKeymap: true,
          searchKeymap: true,
          foldKeymap: true,
          completionKeymap: true,
          lintKeymap: true,
        }}
        className="text-sm"
      />
    </div>
  );
}