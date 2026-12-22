import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  Loader2,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import type { GuardrailEvent, RagasScores } from '../types';

export const PIPELINE_NODES = [
  { id: 'input_guardrail', label: 'Input Guard' },
  { id: 'router', label: 'Router' },
  { id: 'sql_python_generator', label: 'SQL/ML Gen' },
  { id: 'sandboxed_executor', label: 'Sandbox Exec' },
  { id: 'structured_evaluator', label: 'Struct Eval' },
  { id: 'rag_retriever', label: 'RAG Retrieve' },
  { id: 'rag_synthesis', label: 'RAG Synth' },
  { id: 'ragas_evaluator', label: 'RAGAS Eval' },
  { id: 'report_synthesizer', label: 'Report Synth' },
  { id: 'critical_auditor', label: 'Critic Audit' },
  { id: 'output_guardrail', label: 'PII & Badge' },
] as const;

interface PipelineTrackerProps {
  nodeStatuses: Record<string, string>;
  running: boolean;
  retries: { sql: number; rag: number; critic: number };
  sqlStatus: string;
  ragStatus: string;
  ragasScores: RagasScores | null;
  guardrailFlags: GuardrailEvent[];
}

export const PipelineTracker: React.FC<PipelineTrackerProps> = ({
  nodeStatuses,
  running,
  retries,
  sqlStatus,
  ragStatus,
  ragasScores,
  guardrailFlags,
}) => {
  const sqlVerified = guardrailFlags.some((f) => f.stage === 'sql_guardrail' && f.status === 'passed');
  const astPassed = guardrailFlags.some((f) => f.stage === 'python_sandbox' && f.status === 'passed');
  const inputBlocked = guardrailFlags.some((f) => f.stage === 'input_guardrail' && f.status === 'blocked');
  const piiSanitized = guardrailFlags.some((f) => f.stage === 'output_pii_guardrail' && f.status === 'sanitized');

  const renderIcon = (status: string | undefined) => {
    if (status === 'passed' || status === 'sanitized') {
      return <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />;
    }
    if (status === 'blocked') {
      return <XCircle className="h-3.5 w-3.5 text-rose-600" />;
    }
    if (status === 'warning') {
      return <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />;
    }
    if (running && !status) {
      return <Loader2 className="h-3.5 w-3.5 animate-spin text-slate-300" />;
    }
    return <Circle className="h-3.5 w-3.5 text-slate-300" />;
  };

  const hasActivity = Object.keys(nodeStatuses).length > 0 || running;

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2 className="text-xs font-semibold text-slate-800">LangGraph Pipeline</h2>
          {running && (
            <span className="inline-flex items-center gap-1 rounded-full bg-teal-50 px-2 py-0.5 text-[11px] font-medium text-teal-700">
              <Loader2 className="h-3 w-3 animate-spin" />
              Streaming SSE
            </span>
          )}
        </div>

        {/* Retry Counters */}
        <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
          <span className="rounded-md bg-slate-100 px-2 py-0.5 text-slate-700">
            SQL Retries: <strong>{retries.sql}/2</strong>
          </span>
          <span className="rounded-md bg-slate-100 px-2 py-0.5 text-slate-700">
            RAG Retries: <strong>{retries.rag}/2</strong>
          </span>
          <span className="rounded-md bg-slate-100 px-2 py-0.5 text-slate-700">
            Critic: <strong>{retries.critic}/1</strong>
          </span>
        </div>
      </div>

      {/* Node steps */}
      <div className="flex gap-1.5 overflow-x-auto pb-1">
        {PIPELINE_NODES.map((node) => {
          const st = nodeStatuses[node.id];
          const tone =
            st === 'passed' || st === 'sanitized'
              ? 'border-emerald-200 bg-emerald-50/70 text-emerald-900'
              : st === 'blocked'
                ? 'border-rose-300 bg-rose-50 text-rose-900'
                : st === 'warning'
                  ? 'border-amber-200 bg-amber-50 text-amber-900'
                  : 'border-slate-200 bg-slate-50/60 text-slate-500';
          return (
            <div
              key={node.id}
              className={`flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition ${tone}`}
            >
              {renderIcon(st)}
              <span>{node.label}</span>
            </div>
          );
        })}
      </div>

      {/* Guardrail Status Badges */}
      {hasActivity && (
        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
          {inputBlocked ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-[11px] font-medium text-rose-800">
              <ShieldAlert className="h-3 w-3" />
              Pre-Router Guardrail Blocked Request
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-medium text-emerald-800">
              <ShieldCheck className="h-3 w-3" />
              Prompt Injection Filter Passed
            </span>
          )}

          {sqlVerified && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-200 bg-teal-50 px-2.5 py-0.5 text-[11px] font-medium text-teal-800">
              <ShieldCheck className="h-3 w-3" />
              SQL Read-Only Verified
            </span>
          )}

          {astPassed && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 text-[11px] font-medium text-sky-800">
              <ShieldCheck className="h-3 w-3" />
              AST Sandbox Passed
            </span>
          )}

          {typeof ragasScores?.overall === 'number' && (
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                ragasScores.overall >= 0.75
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border-amber-200 bg-amber-50 text-amber-800'
              }`}
            >
              RAGAS: {ragasScores.overall.toFixed(2)}
              {ragStatus === 'low_confidence' ? ' (Low Confidence)' : ''}
            </span>
          )}

          {piiSanitized && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-800">
              PII Redacted
            </span>
          )}

          {sqlStatus === 'degraded' && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-800">
              SQL Fallback Caveat
            </span>
          )}
        </div>
      )}
    </div>
  );
};
