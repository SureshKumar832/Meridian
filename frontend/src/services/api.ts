import type {
  AgentEvent,
  DashboardStats,
  ReportData,
  ResearchDepth,
  ResearchProgressResponse,
  ResearchSessionDetail,
  ResearchSessionSummary,
  SourceItem,
} from '../types/research';

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      if (typeof data?.detail === 'string') {
        message = data.detail;
      } else if (Array.isArray(data?.detail)) {
        message = data.detail.map((d: { msg?: string }) => d.msg ?? 'Validation error').join('; ');
      }
    } catch {
      // ignore non-JSON body
    }
    throw new Error(message);
  }

  return resp.json() as Promise<T>;
}

export const api = {
  getStats: () => request<DashboardStats>('/api/stats'),

  listSessions: (query?: string) =>
    request<ResearchSessionSummary[]>(
      query && query.trim()
        ? `/api/research?q=${encodeURIComponent(query.trim())}`
        : '/api/research'
    ),

  startResearch: (payload: { query: string; depth: ResearchDepth; scope?: string }) =>
    request<{
      research_id: string;
      status: string;
      depth: ResearchDepth;
      max_iterations: number;
      message: string;
    }>('/api/research/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getSession: (id: string) => request<ResearchSessionDetail>(`/api/research/${id}`),

  getProgress: (id: string) => request<ResearchProgressResponse>(`/api/research/${id}/progress`),

  getSources: (id: string) => request<SourceItem[]>(`/api/research/${id}/sources`),

  getReport: (id: string) => request<ReportData>(`/api/research/${id}/report`),

  cancelResearch: (id: string) =>
    request<{ research_id: string; status: string; message: string }>(
      `/api/research/${id}/cancel`,
      { method: 'POST' }
    ),

  deleteSession: (id: string) =>
    request<{ research_id: string; status: string }>(`/api/research/${id}`, {
      method: 'DELETE',
    }),

  downloadUrl: (id: string, format: 'pdf' | 'markdown') =>
    `${API_BASE}/api/research/${id}/download/${format}`,

  subscribeStream(
    id: string,
    onEvent: (event: AgentEvent) => void,
    onDone?: (status?: string) => void,
    onError?: () => void
  ): () => void {
    const es = new EventSource(`${API_BASE}/api/research/${id}/stream`);
    es.onmessage = (msg) => {
      try {
        const parsed = JSON.parse(msg.data) as AgentEvent;
        if (parsed.event_type === 'done') {
          const finalStatus =
            typeof parsed.metadata?.status === 'string' ? parsed.metadata.status : undefined;
          onDone?.(finalStatus);
          es.close();
          return;
        }
        onEvent(parsed);
      } catch {
        // ignore malformed chunk
      }
    };
    es.onerror = () => {
      onError?.();
      es.close();
    };
    return () => es.close();
  },
};
