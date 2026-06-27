import { getAuthHeaders } from '@/lib/api';

/**
 * POST + SSE: stream AI risk summary tokens from /api/analyze/summary.
 * Returns an AbortController so callers can cancel in-flight streams.
 */
export async function streamAiSummary(
  apiBase,
  payload,
  { onChunk, onDone, onError } = {}
) {
  const controller = new AbortController();

  try {
    const response = await fetch(`${apiBase}/analyze/summary`, {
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
      throw new Error(detail || `Summary request failed (${response.status})`);
    }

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
          onError?.(new Error(data.error));
          return controller;
        }
        if (data.text) onChunk?.(data.text);
        if (data.done) {
          onDone?.();
          return controller;
        }
      }
    }

    onDone?.();
  } catch (err) {
    if (err.name !== 'AbortError') {
      onError?.(err);
    }
  }

  return controller;
}
