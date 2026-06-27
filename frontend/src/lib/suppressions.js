import axios from 'axios';
import { API } from '@/App';

export async function markFalsePositive(issue, { filename, filepath, note, reason = 'false_positive' } = {}) {
  const payload = {
    rule_id: issue.rule_id || issue.source || 'unknown',
    filename: filename || undefined,
    filepath: filepath || undefined,
    line: issue.line ?? undefined,
    message: issue.message || undefined,
    category: issue.category || undefined,
    note: note || undefined,
    reason,
  };
  const response = await axios.post(`${API}/suppressions`, payload);
  return response.data;
}

export async function fetchSuppressionAnalytics(limit = 10) {
  const response = await axios.get(`${API}/suppressions/analytics`, { params: { limit } });
  return response.data;
}

export async function fetchSuppressions() {
  const response = await axios.get(`${API}/suppressions`);
  return response.data;
}

export async function removeSuppression(suppressionId) {
  const response = await axios.delete(`${API}/suppressions/${suppressionId}`);
  return response.data;
}
