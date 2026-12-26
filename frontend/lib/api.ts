export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

function csrfToken(): string {
  const found = document.cookie.match(/(?:^|;\s*)csrf=([^;]*)/);
  return found ? decodeURIComponent(found[1]) : "";
}

type ValidationItem = { loc?: (string | number)[]; msg: string };

function toError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return new ApiError(status, "error", detail);
  if (Array.isArray(detail)) {
    const message = (detail as ValidationItem[])
      .map((d) => [d.loc?.filter((p) => p !== "body").join("."), d.msg].filter(Boolean).join(": "))
      .join("; ");
    return new ApiError(status, "invalid", message);
  }
  const { code, message } = (detail ?? {}) as { code?: string; message?: string };
  return new ApiError(status, code ?? "error", message ?? `Request failed (${status})`);
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const method = (init.method ?? "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD") headers.set("x-csrf-token", csrfToken());
  if (typeof init.body === "string") headers.set("content-type", "application/json");
  const response = await fetch(`/api/v1${path}`, { ...init, headers });
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null);
  if (!response.ok) throw toError(response.status, body);
  return body as T;
}
