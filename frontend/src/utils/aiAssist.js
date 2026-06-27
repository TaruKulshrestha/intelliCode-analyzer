import { getAuthHeaders } from '@/lib/api';

/**
 * Generic SSE reader for AI endpoints.
 */
async function readSseStream(response, { onChunk, onDone, onMeta, onError } = {}) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split('\n\n');
    buffer = parts.pop() || '';

    for (const part of parts) {
      const line = part.trim();
      if (!line.startsWith('data: ')) continue;

      let data;
      try {
        data = JSON.parse(line.slice(6));
      } catch {
        continue;
      }

      if (data.error) {
        onError?.(new Error(data.error), data);
        return data;
      }
      if (data.comparison) onMeta?.(data);
      if (data.text) onChunk?.(data.text, data);
      if (data.done) {
        onDone?.(data);
        return data;
      }
    }
  }

  onDone?.();
  return null;
}

export async function streamIssueExplanation(
  apiBase,
  payload,
  { onChunk, onDone, onError } = {}
) {
  const controller = new AbortController();

  try {
    const response = await fetch(`${apiBase}/analyze/explain`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getAuthHeaders(),
      },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });

    if (!response.ok) {
      const detail = await response.text().catch(() => '');
      throw new Error(detail || `Explain request failed (${response.status})`);
    }

    await readSseStream(response, { onChunk, onDone, onError });
  } catch (err) {
    if (err.name !== 'AbortError') onError?.(err);
  }

  return controller;
}

export async function requestAiPatch(apiBase, payload) {
  const response = await fetch(`${apiBase}/analyze/patch`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail || `Patch request failed (${response.status})`);
  }

  return response.json();
}

export async function compareProjects(apiBase, baseline, current) {
  const response = await fetch(`${apiBase}/projects/compare`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
    },
    body: JSON.stringify({ baseline, current }),
  });

  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail || `Project compare request failed (${response.status})`);
  }

  return response.json();
}

export async function compareProjectsById(apiBase, baselineId, currentId) {
  const response = await fetch(`${apiBase}/projects/compare-by-id`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
    },
    body: JSON.stringify({ baseline_id: baselineId, current_id: currentId }),
  });

  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail || `Project compare request failed (${response.status})`);
  }

  return response.json();
}

export async function compareAnalyses(apiBase, baseline, current) {
  const response = await fetch(`${apiBase}/analyze/compare`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeaders(),
    },
    body: JSON.stringify({ baseline, current }),
  });

  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new Error(detail.detail || `Compare request failed (${response.status})`);
  }

  return response.json();
}

export async function streamCompareSummary(
  apiBase,
  payload,
  { onChunk, onDone, onError, onMeta } = {}
) {
  const controller = new AbortController();

  try {
    const response = await fetch(`${apiBase}/analyze/compare/summary`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getAuthHeaders(),
      },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });

    if (!response.ok) {
      const detail = await response.text().catch(() => '');
      throw new Error(detail || `Compare summary failed (${response.status})`);
    }

    await readSseStream(response, { onChunk, onDone, onError, onMeta });
  } catch (err) {
    if (err.name !== 'AbortError') onError?.(err);
  }

  return controller;
}

export async function fetchLlmProviders(apiBase) {
  const response = await fetch(`${apiBase}/analyze/llm/providers`, {
    headers: getAuthHeaders(),
  });
  if (!response.ok) return [];
  return response.json();
}
