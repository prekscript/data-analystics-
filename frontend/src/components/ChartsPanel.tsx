import React from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { ChartConfig } from '../types';

interface ChartsPanelProps {
  charts: ChartConfig[];
}

function fmtCompact(val: unknown): string {
  if (typeof val !== 'number') return String(val ?? '');
  if (Math.abs(val) >= 1_000_000) return `$${(val / 1_000_000).toFixed(2)}M`;
  if (Math.abs(val) >= 1_000) return `$${(val / 1_000).toFixed(0)}k`;
  return val.toFixed(2).replace(/\.00$/, '');
}

function fmtTooltip(val: unknown, name: string): [string, string] {
  if (typeof val !== 'number') return [String(val ?? ''), name];
  const low = name.toLowerCase();
  if (low.includes('churn') || low.includes('%')) return [`${val.toFixed(2)}%`, name];
  if (low.includes('ticket')) return [`${Math.round(val)}`, name];
  if (low.includes('revenue') || low.includes('spend') || low.includes('trend') || low.includes('month')) {
    return [`$${val.toLocaleString(undefined, { maximumFractionDigits: 2 })}`, name];
  }
  return [val.toLocaleString(undefined, { maximumFractionDigits: 3 }), name];
}

export const ChartsPanel: React.FC<ChartsPanelProps> = ({ charts }) => {
  if (!charts || charts.length === 0) return null;

  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
      {charts.map((chart) => (
        <div
          key={chart.id}
          className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
        >
          <div className="mb-3">
            <h3 className="text-sm font-semibold text-slate-900">{chart.title}</h3>
            {chart.subtitle && (
              <p className="mt-0.5 text-xs text-slate-500">{chart.subtitle}</p>
            )}
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              {chart.type === 'line' ? (
                <LineChart data={chart.data} margin={{ top: 6, right: 12, left: 4, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis
                    dataKey={chart.xKey}
                    tick={{ fontSize: 10, fill: '#64748b' }}
                    interval="preserveStartEnd"
                  />
                  <YAxis tickFormatter={fmtCompact} tick={{ fontSize: 10, fill: '#64748b' }} width={58} />
                  <Tooltip formatter={fmtTooltip} contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  {(chart.series || []).map((s) => (
                    <Line
                      key={s.key}
                      type="monotone"
                      dataKey={s.key}
                      name={s.label}
                      stroke={s.color}
                      strokeWidth={2}
                      dot={{ r: 2.5 }}
                      activeDot={{ r: 5 }}
                    />
                  ))}
                </LineChart>
              ) : chart.type === 'scatter' ? (
                <ComposedChart data={chart.data} margin={{ top: 6, right: 12, left: 4, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis
                    dataKey={chart.xKey}
                    type="number"
                    domain={['dataMin - 10000', 'dataMax + 10000']}
                    tickFormatter={fmtCompact}
                    tick={{ fontSize: 10, fill: '#64748b' }}
                    name="Marketing Spend"
                  />
                  <YAxis
                    tickFormatter={fmtCompact}
                    tick={{ fontSize: 10, fill: '#64748b' }}
                    width={58}
                  />
                  <Tooltip formatter={fmtTooltip} contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Scatter
                    dataKey={chart.yKey || 'revenue'}
                    name="Observed Revenue ($)"
                    fill="#0f766e"
                  />
                  {chart.lineKey && (
                    <Line
                      type="linear"
                      dataKey={chart.lineKey}
                      name="OLS Regression Line ($)"
                      stroke="#d97706"
                      strokeWidth={2}
                      dot={false}
                    />
                  )}
                </ComposedChart>
              ) : chart.type === 'bar_line' ? (
                <ComposedChart data={chart.data} margin={{ top: 6, right: 12, left: 0, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey={chart.xKey} tick={{ fontSize: 10, fill: '#64748b' }} />
                  <YAxis yAxisId="left" tick={{ fontSize: 10, fill: '#64748b' }} width={40} />
                  <YAxis
                    yAxisId="right"
                    orientation="right"
                    tick={{ fontSize: 10, fill: '#64748b' }}
                    tickFormatter={(v) => `${v}%`}
                    width={40}
                  />
                  <Tooltip formatter={fmtTooltip} contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  {(chart.series || []).map((s, idx) =>
                    idx === 0 ? (
                      <Bar
                        key={s.key}
                        yAxisId="left"
                        dataKey={s.key}
                        name={s.label}
                        fill={s.color}
                        radius={[4, 4, 0, 0]}
                        fillOpacity={0.85}
                      />
                    ) : (
                      <Line
                        key={s.key}
                        yAxisId="right"
                        type="monotone"
                        dataKey={s.key}
                        name={s.label}
                        stroke={s.color}
                        strokeWidth={2}
                        dot={{ r: 2.5 }}
                      />
                    )
                  )}
                </ComposedChart>
              ) : (
                <BarChart data={chart.data} margin={{ top: 6, right: 12, left: 4, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey={chart.xKey} tick={{ fontSize: 10, fill: '#64748b' }} />
                  <YAxis tickFormatter={fmtCompact} tick={{ fontSize: 10, fill: '#64748b' }} width={58} />
                  <Tooltip formatter={fmtTooltip} contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  {(chart.series || []).map((s) => (
                    <Bar
                      key={s.key}
                      dataKey={s.key}
                      name={s.label}
                      fill={s.color}
                      radius={[4, 4, 0, 0]}
                    />
                  ))}
                </BarChart>
              )}
            </ResponsiveContainer>
          </div>
        </div>
      ))}
    </div>
  );
};
