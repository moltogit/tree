import type { components } from '@/core/api-types';
import { API_PREFIX } from '@/core/config';

export type HealthResponse = components['schemas']['HealthResponse'];
export type ProblemDetails = components['schemas']['ProblemDetails'];

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;
  readonly detail: string | undefined;
  readonly errors: unknown;

  constructor(
    status: number,
    message: string,
    options?: { code?: string | undefined; detail?: string | undefined; errors?: unknown },
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = options?.code;
    this.detail = options?.detail;
    this.errors = options?.errors;
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE';
  body?: unknown;
  signal?: AbortSignal;
}

export async function requestJson<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, signal } = options;
  const headers: Record<string, string> = {
    Accept: 'application/json',
  };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }

  const response = await fetch(`${API_PREFIX}${path}`, {
    method,
    headers,
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    ...(signal ? { signal } : {}),
  });

  if (!response.ok) {
    let problem: Partial<ProblemDetails> | null;
    try {
      problem = (await response.json()) as Partial<ProblemDetails>;
    } catch {
      problem = null;
    }
    const detail = problem?.detail ?? undefined;
    const message = detail ?? problem?.title ?? `Request failed with status ${response.status}`;
    throw new ApiError(response.status, message, {
      code: problem?.code,
      detail,
      errors: problem?.errors,
    });
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export async function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/health', signal ? { signal } : {});
}
