import React from 'react';
import { ShieldAlert } from 'lucide-react';
import type { BlockedPayload } from '../types';

interface BlockedAlertProps {
  blocked: BlockedPayload;
}

export const BlockedAlert: React.FC<BlockedAlertProps> = ({ blocked }) => {
  return (
    <div className="rounded-xl border border-rose-300 bg-rose-50 p-5 text-rose-950 shadow-xs">
      <div className="flex items-start gap-3">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-rose-600 text-white">
          <ShieldAlert className="h-5 w-5" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold">Request Blocked by Security Guardrails</h3>
            <span className="rounded-md border border-rose-300 bg-white px-2 py-0.5 font-mono text-[11px] font-medium text-rose-700">
              {blocked.rule}
            </span>
          </div>
          <p className="mt-1.5 text-sm leading-relaxed text-rose-900">{blocked.reason}</p>

          <div className="mt-3 space-y-1.5 rounded-lg border border-rose-200 bg-white/80 p-3">
            <div className="text-[11px] font-semibold text-rose-800">
              Zero execution occurred — DuckDB and Python sandbox were never invoked.
            </div>
            {blocked.guardrail_flags.map((f, i) => (
              <div key={i} className="font-mono text-[11px] text-rose-700">
                [{f.stage}] {f.rule}: {f.status.toUpperCase()} — {f.detail}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
