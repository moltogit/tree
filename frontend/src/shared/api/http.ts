import type { components } from '@/core/api-types';
import { API_PREFIX } from '@/core/config';

export type HealthResponse = components['schemas']['HealthResponse'];

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export async function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const response = await fetch(`${API_PREFIX}/health`, {
    method: 'GET',
    headers: { Accept: 'application/json' },
    ...(signal ? { signal } : {}),
  });

  if (!response.ok) {
    throw new ApiError(response.status, `Health request failed with status ${response.status}`);
  }

  return (await response.json()) as HealthResponse;
}
