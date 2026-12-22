import React, { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Code2,
  Database,
  FileSearch,
  ScrollText,
  ShieldCheck,
  Terminal,
} from 'lucide-react';
import type { AnalysisResult } from '../types';

interface AuditDrawerProps {
  result: AnalysisResult;
  defaultOpen?: boolean;
}

type TabKey = 'sql' | 'python' | 'rag' | 'critic' | 'guardrails' | 'prompts';

export const AuditDrawer: React.FC<AuditDrawerProps> = ({ result, defaultOpen = false }) => {
  const [open, setOpen] = useState(defaultOpen);
  const [tab, setTab] = useState<TabKey>('sql');

  const tabs: { id: TabKey; label: string; icon: React.ReactNode }[] = [
    { id: 'sql', label: 'SQL Query', icon: <Database className="h-3.5 w-3.5" /> },
    { id: 'python', label: 'Python Script', icon: <Code2 className="h-3.5 w-3.5" /> },
    { id: 'rag', label: 'RAG & RAGAS', icon: <FileSearch className="h-3.5 w-3.5" /> },
    { id: 'critic', label: 'Critic Audit', icon: <ShieldCheck className="h-3.5 w-3.5" /> },
    { id: 'guardrails', label: 'Guardrails & Trace', icon: <Terminal className="h-3.5 w-3.5" /> },
    { id: 'prompts', label: 'Prompt Contracts', icon: <ScrollText className="h-3.5 w-3.5" /> },
  ];

  const previewCols =
    result.sql_result_preview && result.sql_result_preview.length > 0
      ? Object.keys(result.sql_result_preview[0])
      : [];

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-5 py-3.5 text-left transition hover:bg-slate-50"
      >
        <div className="flex flex-wrap items-center gap-2.5">
          <ShieldCheck className="h-4 w-4 text-teal-700" />
          <span className="text-sm font-semibold text-slate-900">
            Audit &amp; Guardrails Drawer
          </span>
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
            {result.guardrail_flags.length} checks · {result.warnings.length} warnings
          </span>
          {result.critic_result?.approved ? (
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
              <CheckCircle2 className="h-3 w-3" />
              Critic Approved
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-700">
              <AlertTriangle className="h-3 w-3" />
              Critic Flagged
            </span>
          )}
        </div>
        {open ? (
          <ChevronUp className="h-4 w-4 text-slate-400" />
        ) : (
          <ChevronDown className="h-4 w-4 text-slate-400" />
        )}
      </button>

      {open && (
        <div className="border-t border-slate-200">
          {/* Tabs */}
          <div className="flex gap-1 overflow-x-auto border-b border-slate-200 bg-slate-50 px-4 pt-2">
            {tabs.map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className={`flex shrink-0 items-center gap-1.5 rounded-t-lg border-x border-t px-3 py-2 text-xs font-medium transition ${
                  tab === t.id
                    ? '-mb-px border-slate-200 bg-white text-teal-800'
                    : 'border-transparent text-slate-500 hover:text-slate-800'
                }`}
              >
                {t.icon}
                {t.label}
              </button>
            ))}
          </div>

          <div className="p-5">
            {tab === 'sql' && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="rounded bg-teal-50 px-2 py-0.5 font-medium text-teal-800">
                    Read-Only DuckDB
                  </span>
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-slate-700">
                    {result.sql_row_count} rows returned
                  </span>
                  {result.sql_limit_enforced && (
                    <span className="rounded bg-sky-50 px-2 py-0.5 font-mono text-sky-800">
                      LIMIT 10000 enforced
                    </span>
                  )}
                </div>
                <pre className="overflow-x-auto rounded-lg bg-slate-900 p-4 font-mono text-xs leading-relaxed text-slate-100">
                  {result.validated_sql || result.sql_query || 'No SQL executed for this query.'}
                </pre>

                {previewCols.length > 0 && (
                  <div className="overflow-x-auto rounded-lg border border-slate-200">
                    <table className="w-full border-collapse text-left font-mono text-[11px]">
                      <thead className="bg-slate-50">
                        <tr>
                          {previewCols.map((col) => (
                            <th
                              key={col}
                              className="whitespace-nowrap border-b border-slate-200 px-3 py-2 font-semibold text-slate-600"
                            >
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {result.sql_result_preview.slice(0, 8).map((row, i) => (
                          <tr key={i} className="border-b border-slate-100 last:border-b-0">
                            {previewCols.map((col) => (
                              <td key={col} className="whitespace-nowrap px-3 py-1.5 text-slate-700">
                                {String(row[col] ?? '')}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}

            {tab === 'python' && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="rounded bg-sky-50 px-2 py-0.5 font-medium text-sky-800">
                    AST Import &amp; Builtin Whitelist Verified
                  </span>
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-slate-700">
                    Subprocess: {result.python_duration_ms.toFixed(0)} ms / 10000 ms cap
                  </span>
                </div>
                <pre className="max-h-96 overflow-auto rounded-lg bg-slate-900 p-4 font-mono text-xs leading-relaxed text-slate-100">
                  {result.python_code || 'No Python script executed.'}
                </pre>
                {result.python_stdout && (
                  <div>
                    <div className="mb-1 text-xs font-semibold text-slate-700">Stdout</div>
                    <pre className="rounded-lg bg-slate-100 p-3 font-mono text-xs text-slate-800">
                      {result.python_stdout}
                    </pre>
                  </div>
                )}
              </div>
            )}

            {tab === 'rag' && (
              <div className="space-y-4">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  {[
                    { label: 'Faithfulness', val: result.ragas_scores?.faithfulness },
                    { label: 'Answer Relevancy', val: result.ragas_scores?.answer_relevancy },
                    { label: 'Context Precision', val: result.ragas_scores?.context_precision },
                  ].map((m) => {
                    const num = typeof m.val === 'number' ? m.val : null;
                    return (
                      <div key={m.label} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <div className="text-[11px] font-medium text-slate-500">{m.label}</div>
                        <div className="mt-1 font-mono text-lg font-semibold text-slate-900">
                          {num !== null ? num.toFixed(3) : 'N/A'}
                        </div>
                        {num !== null && (
                          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                            <div
                              className={`h-full rounded-full ${
                                num >= 0.75 ? 'bg-emerald-600' : 'bg-amber-500'
                              }`}
                              style={{ width: `${Math.min(100, Math.round(num * 100))}%` }}
                            />
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>

                <div className="space-y-2.5">
                  {(result.retrieved_chunks || []).map((chunk) => (
                    <div
                      key={chunk.chunk_id}
                      className="rounded-lg border border-slate-200 bg-white p-3 text-xs"
                    >
                      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono font-semibold text-sky-800">
                          [{chunk.chunk_id}]
                        </span>
                        <span className="text-[11px] text-slate-500">
                          {chunk.doc_name} · cosine sim {chunk.similarity.toFixed(3)}
                        </span>
                      </div>
                      <p className="leading-relaxed text-slate-700">{chunk.text}</p>
                    </div>
                  ))}
                  {(!result.retrieved_chunks || result.retrieved_chunks.length === 0) && (
                    <p className="text-xs text-slate-500">No RAG chunks retrieved for this run.</p>
                  )}
                </div>
              </div>
            )}

            {tab === 'critic' && (
              <div className="space-y-3">
                <div className="flex items-center gap-2 text-xs font-medium">
                  {result.critic_result?.approved ? (
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-emerald-800">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Approved (approved: true)
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-3 py-1 text-amber-800">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      Flagged (approved: false)
                    </span>
                  )}
                </div>
                <pre className="rounded-lg bg-slate-900 p-4 font-mono text-xs text-slate-100">
                  {JSON.stringify(result.critic_result || {}, null, 2)}
                </pre>
              </div>
            )}

            {tab === 'guardrails' && (
              <div className="space-y-4">
                <div>
                  <h4 className="mb-2 text-xs font-semibold text-slate-700">Guardrail Events</h4>
                  <div className="space-y-1.5">
                    {result.guardrail_flags.map((flag, i) => (
                      <div
                        key={i}
                        className="flex flex-wrap items-start justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
                      >
                        <div>
                          <span className="font-mono font-semibold text-slate-800">
                            {flag.stage}
                          </span>
                          <span className="mx-1.5 text-slate-400">·</span>
                          <span className="font-mono text-[11px] text-slate-600">{flag.rule}</span>
                          <p className="mt-0.5 text-slate-600">{flag.detail}</p>
                        </div>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                            flag.status === 'passed'
                              ? 'bg-emerald-100 text-emerald-800'
                              : flag.status === 'sanitized'
                                ? 'bg-amber-100 text-amber-800'
                                : flag.status === 'blocked'
                                  ? 'bg-rose-100 text-rose-800'
                                  : 'bg-slate-200 text-slate-800'
                          }`}
                        >
                          {flag.status}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <h4 className="mb-2 text-xs font-semibold text-slate-700">Execution Trace</h4>
                  <div className="space-y-1">
                    {result.trace_events.map((ev, i) => (
                      <div
                        key={i}
                        className="flex items-start justify-between gap-3 rounded border border-slate-100 bg-white px-3 py-1.5 text-xs"
                      >
                        <div>
                          <span className="font-mono font-medium text-slate-800">{ev.node}</span>
                          <span className="ml-2 text-slate-600">{ev.message}</span>
                        </div>
                        <span className="shrink-0 font-mono text-[10px] text-slate-400">
                          {ev.duration_ms.toFixed(1)} ms
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {tab === 'prompts' && (
              <div className="space-y-4">
                {Object.entries(result.prompt_contracts || {}).map(([name, tpl]) => (
                  <div key={name} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                    <div className="mb-2 font-mono text-xs font-semibold text-teal-800">
                      {name}
                    </div>
                    <pre className="whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-slate-700">
                      {tpl}
                    </pre>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
