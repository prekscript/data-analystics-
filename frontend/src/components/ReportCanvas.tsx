import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { AlertTriangle, Check, Copy, Lock } from 'lucide-react';
import type { AnalysisResult } from '../types';

interface ReportCanvasProps {
  result: AnalysisResult;
}

export const ReportCanvas: React.FC<ReportCanvasProps> = ({ result }) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(result.final_report);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const piiCount = result.pii_redactions?.reduce((acc, r) => acc + r.count, 0) || 0;

  return (
    <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold text-slate-800">Executive Report</span>
          <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[10px] font-medium uppercase text-slate-600">
            route: {result.route}
          </span>
          {piiCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded-md border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800">
              <Lock className="h-3 w-3" />
              {piiCount} PII item{piiCount === 1 ? '' : 's'} redacted
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 transition hover:bg-slate-100"
        >
          {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? 'Copied' : 'Copy Markdown'}
        </button>
      </div>

      {result.low_context_confidence && (
        <div className="mx-5 mt-4 flex items-start gap-2.5 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <div>
            <strong>Low Context Confidence Banner:</strong> RAGAS faithfulness or answer relevancy
            remained below the 0.75 threshold after bounded retries. Qualitative insights should be
            verified against source documents.
          </div>
        </div>
      )}

      <div className="report-prose px-6 py-5">
        <ReactMarkdown remarkPlugins={[remarkGfm]}>{result.final_report}</ReactMarkdown>
      </div>
    </div>
  );
};
