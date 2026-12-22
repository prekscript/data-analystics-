import type {
  AnalysisResult,
  BlockedPayload,
  DatasetsResponse,
  NodeCompleteEvent,
} from './types';

const API_BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000';

export async function fetchDatasets(): Promise<DatasetsResponse> {
  const res = await fetch(`${API_BASE}/datasets`);
  if (!res.ok) throw new Error(`Failed to fetch datasets (${res.status})`);
  return res.json();
}

export async function seedSampleData(): Promise<void> {
  const res = await fetch(`${API_BASE}/seed`, { method: 'POST' });
  if (!res.ok) throw new Error(`Failed to seed datasets (${res.status})`);
}

export async function uploadStructuredFile(file: File): Promise<{ guardrail: string }> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(`${API_BASE}/upload-structured`, { method: 'POST', body: form });
  const body = await res.json();
  if (!res.ok) throw new Error(body.detail || `Upload failed (${res.status})`);
  return body;
}

export async function uploadUnstructuredFile(file: File): Promise<{ guardrail: string }> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch(`${API_BASE}/upload-unstructured`, { method: 'POST', body: form });
  const body = await res.json();
  if (!res.ok) throw new Error(body.detail || `Upload failed (${res.status})`);
  return body;
}

export interface StreamHandlers {
  onNodeComplete: (ev: NodeCompleteEvent) => void;
  onBlocked: (payload: BlockedPayload) => void;
  onFinal: (result: AnalysisResult) => void;
  onError: (msg: string) => void;
}

export async function streamAnalysis(
  query: string,
  allowPii: boolean,
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const res = await fetch(`${API_BASE}/analyze-stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, allow_pii: allowPii }),
    signal,
  });

  if (!res.ok || !res.body) {
    throw new Error(`Stream request failed (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  const dispatchBlock = (block: string) => {
    const lines = block.split('\n');
    let eventName = 'message';
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    const raw = dataLines.join('\n');
    try {
      const parsed = JSON.parse(raw);
      if (eventName === 'node_complete') handlers.onNodeComplete(parsed);
      else if (eventName === 'blocked') handlers.onBlocked(parsed);
      else if (eventName === 'final') handlers.onFinal(parsed);
      else if (eventName === 'error') handlers.onError(parsed.message || 'Unknown pipeline error');
    } catch {
      // Ignore malformed chunk
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, idx).trim();
      buffer = buffer.slice(idx + 2);
      if (block) dispatchBlock(block);
    }
  }
  if (buffer.trim()) dispatchBlock(buffer.trim());
}
