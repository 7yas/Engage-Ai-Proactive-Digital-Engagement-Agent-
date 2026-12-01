const BASE = 'http://localhost:8000/api';

async function req(path: string, opts: RequestInit = {}) {
  const response = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    ...opts,
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export const api = {
  customers: (query = '') => req('/customers' + query),
  customer: (id: string) => req('/customers/' + encodeURIComponent(id)),
  pipeline: (id: string) => req('/run-pipeline/' + encodeURIComponent(id), { method: 'POST' }),
  analytics: () => req('/analytics'),
  decisions: () => req('/decisions'),
  engagements: () => req('/engagements'),
  escalations: () => req('/escalations'),
  audit: () => req('/audit-logs'),
  signals: () => req('/signals'),
  datasetInfo: () => req('/dataset-info'),
  aiStatus: () => req('/ai-status'),
  customerChat: (id: string, message: string, conversation: { role: string; content: string }[]) =>
    req('/customers/' + encodeURIComponent(id) + '/chat', {
      method: 'POST',
      body: JSON.stringify({ message, conversation }),
    }),
  chatHistory: (id: string) => req('/customers/' + encodeURIComponent(id) + '/chat-history'),
  clearChatHistory: (id: string) =>
    req('/customers/' + encodeURIComponent(id) + '/chat-history', { method: 'DELETE' }),
  notifications: (id: string) => req('/customers/' + encodeURIComponent(id) + '/notifications'),
  interactNotification: (dispatchId: string, action: 'opened' | 'clicked' | 'dismissed') =>
    req('/notifications/' + encodeURIComponent(dispatchId) + '/interact', {
      method: 'POST',
      body: JSON.stringify({ action }),
    }),
  updatePreferences: (
    id: string,
    prefs: { preferred_channel?: string; preferred_contact_hour?: number; marketing_opt_out?: boolean }
  ) =>
    req('/customers/' + encodeURIComponent(id) + '/preferences', {
      method: 'PATCH',
      body: JSON.stringify(prefs),
    }),
  guardrails: () => req('/guardrails'),
  dispatches: () => req('/dispatches'),
  performance: () => req('/performance'),
  mcpStatus: () => req('/mcp-status'),
};
