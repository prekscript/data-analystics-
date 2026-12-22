import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  Loader2,
  Lock,
  Send,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react';
import {
  fetchDatasets,
  seedSampleData,
  streamAnalysis,
  uploadStructuredFile,
  uploadUnstructuredFile,
} from './api';
import { AuditDrawer } from './components/AuditDrawer';
import { BlockedAlert } from './components/BlockedAlert';
import { ChartsPanel } from './components/ChartsPanel';
import { PipelineTracker } from './components/PipelineTracker';
import { ReportCanvas } from './components/ReportCanvas';
import { Sidebar } from './components/Sidebar';
import type {
  AnalysisResult,
  BlockedPayload,
  GuardrailEvent,
  GuardrailLimits,
  RagasScores,
  TableSchema,
  UnstructuredDoc,
} from './types';

const DEFAULT_QUERY =
  'Correlate marketing spend with revenue using SciPy, forecast next month, and compare against executive risk notes';

export default function App() {
  const [tables, setTables] = useState<TableSchema[]>([]);
  const [docs, setDocs] = useState<UnstructuredDoc[]>([]);
  const [limits, setLimits] = useState<GuardrailLimits | null>(null);
  const [engineMode, setEngineMode] = useState<string>('deterministic-local');
  const [loadingDatasets, setLoadingDatasets] = useState(false);
  const [uploadNotice, setUploadNotice] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  const [query, setQuery] = useState(DEFAULT_QUERY);
  const [allowPii, setAllowPii] = useState(false);
  const [running, setRunning] = useState(false);
  const [streamError, setStreamError] = useState<string | null>(null);

  const [nodeStatuses, setNodeStatuses] = useState<Record<string, string>>({});
  const [retries, setRetries] = useState({ sql: 0, rag: 0, critic: 0 });
  const [sqlStatus, setSqlStatus] = useState('pending');
  const [ragStatus, setRagStatus] = useState('pending');
  const [ragasScores, setRagasScores] = useState<RagasScores | null>(null);
  const [guardrailFlags, setGuardrailFlags] = useState<GuardrailEvent[]>([]);

  const [blocked, setBlocked] = useState<BlockedPayload | null>(null);
  const [result, setResult] = useState<AnalysisResult | null>(null);

  const loadCatalog = useCallback(async () => {
    setLoadingDatasets(true);
    try {
      const data = await fetchDatasets();
      setTables(data.structured_tables);
      setDocs(data.unstructured_docs);
      setLimits(data.guardrails);
      setEngineMode(data.engine_mode);
    } catch (err) {
      setUploadNotice({
        kind: 'err',
        text: err instanceof Error ? err.message : 'Unable to reach backend API on :8000',
      });
    } finally {
      setLoadingDatasets(false);
    }
  }, []);

  useEffect(() => {
    loadCatalog();
  }, [loadCatalog]);

  const handleSeed = async () => {
    setUploadNotice(null);
    setLoadingDatasets(true);
    try {
      await seedSampleData();
      await loadCatalog();
      setUploadNotice({ kind: 'ok', text: 'Seeded sales_data.csv & executive_notes.txt.' });
    } catch (err) {
      setUploadNotice({ kind: 'err', text: err instanceof Error ? err.message : 'Seed failed' });
    } finally {
      setLoadingDatasets(false);
    }
  };

  const handleUploadStructured = async (file: File) => {
    setUploadNotice(null);
    try {
      const res = await uploadStructuredFile(file);
      await loadCatalog();
      setUploadNotice({ kind: 'ok', text: res.guardrail });
    } catch (err) {
      setUploadNotice({ kind: 'err', text: err instanceof Error ? err.message : 'Upload failed' });
    }
  };

  const handleUploadUnstructured = async (file: File) => {
    setUploadNotice(null);
    try {
      const res = await uploadUnstructuredFile(file);
      await loadCatalog();
      setUploadNotice({ kind: 'ok', text: res.guardrail });
    } catch (err) {
      setUploadNotice({ kind: 'err', text: err instanceof Error ? err.message : 'Upload failed' });
    }
  };

  const runQuery = async (overrideQuery?: string) => {
    const activeQuery = (overrideQuery ?? query).trim();
    if (!activeQuery || running) return;
    if (overrideQuery) setQuery(overrideQuery);

    setRunning(true);
    setStreamError(null);
    setBlocked(null);
    setResult(null);
    setNodeStatuses({});
    setRetries({ sql: 0, rag: 0, critic: 0 });
    setSqlStatus('pending');
    setRagStatus('pending');
    setRagasScores(null);
    setGuardrailFlags([]);

    try {
      await streamAnalysis(activeQuery, allowPii, {
        onNodeComplete: (ev) => {
          setNodeStatuses((prev) => ({ ...prev, [ev.node]: ev.status }));
          setRetries(ev.retries);
          setSqlStatus(ev.sql_status);
          setRagStatus(ev.rag_status);
          if (ev.ragas_scores) setRagasScores(ev.ragas_scores);
          setGuardrailFlags(ev.guardrail_flags || []);
        },
        onBlocked: (payload) => {
          setBlocked(payload);
          setGuardrailFlags(payload.guardrail_flags || []);
        },
        onFinal: (finalRes) => {
          setResult(finalRes);
          setRetries(finalRes.retries);
          setSqlStatus(finalRes.sql_status);
          setRagStatus(finalRes.rag_status);
          setRagasScores(finalRes.ragas_scores || null);
          setGuardrailFlags(finalRes.guardrail_flags || []);
        },
        onError: (msg) => setStreamError(msg),
      });
    } catch (err) {
      setStreamError(err instanceof Error ? err.message : 'Analysis request failed');
    } finally {
      setRunning(false);
    }
  };

  const struct = result?.structured_output || {};
  const showCorrelationKpis = struct.analysis_type === 'correlation_and_forecast';

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 lg:flex-row">
      <Sidebar
        tables={tables}
        docs={docs}
        limits={limits}
        engineMode={engineMode}
        loading={loadingDatasets}
        onSeed={handleSeed}
        onUploadStructured={handleUploadStructured}
        onUploadUnstructured={handleUploadUnstructured}
        onSelectPreset={(presetQuery) => setQuery(presetQuery)}
        uploadNotice={uploadNotice}
      />

      <main className="min-w-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-6xl flex-col gap-5 p-4 sm:p-6">
          {/* Query Composer */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              runQuery();
            }}
            className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
          >
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <label htmlFor="query-input" className="text-xs font-semibold text-slate-700">
                Ask a hybrid, statistical, or executive document question
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-slate-600">
                <input
                  type="checkbox"
                  checked={!allowPii}
                  onChange={(e) => setAllowPii(!e.target.checked)}
                  className="h-3.5 w-3.5 rounded border-slate-300 text-teal-700 focus:ring-teal-600"
                />
                <Lock className="h-3 w-3 text-slate-500" />
                Redact PII
              </label>
            </div>
            <div className="flex flex-col gap-2.5 sm:flex-row">
              <textarea
                id="query-input"
                rows={2}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                    e.preventDefault();
                    runQuery();
                  }
                }}
                placeholder="e.g., Correlate marketing spend with revenue using SciPy, forecast next month, and compare against executive risk notes"
                className="flex-1 resize-none rounded-lg border border-slate-300 bg-slate-50 px-3.5 py-2.5 text-sm text-slate-900 placeholder-slate-400 transition focus:border-teal-600 focus:bg-white focus:outline-none focus:ring-2 focus:ring-teal-600/15"
              />
              <button
                type="submit"
                disabled={running || !query.trim()}
                className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg bg-teal-700 px-5 py-2.5 text-sm font-medium text-white transition hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {running ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Running
                  </>
                ) : (
                  <>
                    <Send className="h-4 w-4" />
                    Run Analysis
                  </>
                )}
              </button>
            </div>
          </form>

          {/* Live Pipeline Tracker */}
          <PipelineTracker
            nodeStatuses={nodeStatuses}
            running={running}
            retries={retries}
            sqlStatus={sqlStatus}
            ragStatus={ragStatus}
            ragasScores={ragasScores}
            guardrailFlags={guardrailFlags}
          />

          {streamError && (
            <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
              <AlertCircle className="h-4 w-4 shrink-0" />
              {streamError}
            </div>
          )}

          {blocked && <BlockedAlert blocked={blocked} />}

          {/* Empty welcome state */}
          {!running && !blocked && !result && (
            <div className="rounded-xl border border-dashed border-slate-300 bg-white/70 px-6 py-12 text-center">
              <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-xl bg-teal-50 text-teal-700">
                <Activity className="h-5 w-5" />
              </div>
              <h3 className="text-sm font-semibold text-slate-900">
                Ready for Verified Hybrid Analysis
              </h3>
              <p className="mx-auto mt-1.5 max-w-lg text-xs leading-relaxed text-slate-500">
                Run the prefilled query to execute read-only DuckDB SQL, SciPy correlation tests &amp;
                scikit-learn forecasting in an AST-verified subprocess, ChromaDB RAG with RAGAS
                scoring, and Critical Auditor verification.
              </p>
            </div>
          )}

          {/* KPI Strip */}
          {result && showCorrelationKpis && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span>Pearson Correlation (r)</span>
                  <TrendingUp className="h-3.5 w-3.5 text-teal-700" />
                </div>
                <div className="mt-1.5 font-mono text-xl font-bold text-slate-900">
                  {Number(struct.pearson_r).toFixed(4)}
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">
                  p = {String(struct.pearson_p_value)}
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="text-xs text-slate-500">Marginal ROI Multiplier</div>
                <div className="mt-1.5 font-mono text-xl font-bold text-slate-900">
                  {Number(struct.marginal_roi_slope).toFixed(2)}x
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">
                  Spend R² = {Number(struct.spend_model_r2).toFixed(4)}
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="text-xs text-slate-500">
                  Forecast ({String(struct.next_month)})
                </div>
                <div className="mt-1.5 font-mono text-xl font-bold text-slate-900">
                  ${Number(struct.forecast_revenue_trend).toLocaleString(undefined, { maximumFractionDigits: 0 })}
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">
                  95% CI ${Number(struct.forecast_ci_low).toLocaleString(undefined, { maximumFractionDigits: 0 })}–$
                  {Number(struct.forecast_ci_high).toLocaleString(undefined, { maximumFractionDigits: 0 })}
                </div>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span>APAC Peak Churn</span>
                  <ShieldCheck className="h-3.5 w-3.5 text-amber-600" />
                </div>
                <div className="mt-1.5 font-mono text-xl font-bold text-rose-700">
                  {Number(struct.apac_peak_churn_rate).toFixed(2)}%
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">
                  {String(struct.apac_peak_churn_month)} · {String(struct.apac_peak_support_tickets)} tickets
                </div>
              </div>
            </div>
          )}

          {/* Interactive Charts */}
          {result && result.chart_config.length > 0 && <ChartsPanel charts={result.chart_config} />}

          {/* Executive Markdown Report */}
          {result && <ReportCanvas result={result} />}

          {/* Collapsible Audit & Guardrails Drawer */}
          {result && <AuditDrawer result={result} defaultOpen={false} />}
        </div>
      </main>
    </div>
  );
}
