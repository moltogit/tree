import { ApiError } from '@/shared/api/http';

export function describeAnalyticsError(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.detail ?? error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}
