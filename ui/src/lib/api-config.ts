const rawBaseUrl = import.meta.env.VITE_API_BASE_URL as string | undefined;

// Empty base means same-origin requests. In development, Vite proxies /api to
// the FastAPI server, keeping the HttpOnly refresh cookie same-site.
export const API_BASE_URL = (rawBaseUrl || "").replace(/\/$/, "");
