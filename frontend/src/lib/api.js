const API_KEY = import.meta.env.VITE_API_KEY?.trim() || '';

export function getAuthHeaders() {
  if (!API_KEY) return {};
  return { 'X-API-Key': API_KEY };
}

export function configureApiClient(axios) {
  if (API_KEY) {
    axios.defaults.headers.common['X-API-Key'] = API_KEY;
  }
}
