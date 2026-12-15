import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  getKinship,
  getOrigins,
  getTimeline,
  searchExternalConnector,
} from '@/shared/api/treeApi';

function jsonResponse(body: unknown): Response {
  return {
    ok: true,
    status: 200,
    json: async () => body,
  } as Response;
}

describe('treeApi analytics endpoints', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('builds encoded kinship URL with query params and forwards signal', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({}));
    vi.stubGlobal('fetch', fetchMock);
    const controller = new AbortController();

    await getKinship('tree/1', 'person a', 'person&b', controller.signal);

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/trees/tree%2F1/analytics/kinship?person_a_id=person+a&person_b_id=person%26b',
      expect.objectContaining({ method: 'GET', signal: controller.signal }),
    );
  });

  it('calls timeline and origins endpoints with signal', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({}));
    vi.stubGlobal('fetch', fetchMock);
    const controller = new AbortController();

    await getTimeline('tree-1', controller.signal);
    await getOrigins('tree-1', controller.signal);

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      '/api/v1/trees/tree-1/analytics/timeline',
      expect.objectContaining({ method: 'GET', signal: controller.signal }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      '/api/v1/trees/tree-1/analytics/origins',
      expect.objectContaining({ method: 'GET', signal: controller.signal }),
    );
  });

  it('encodes external connector search query and provider', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({}));
    vi.stubGlobal('fetch', fetchMock);

    await searchExternalConnector('tree-1', {
      query: 'Ana María & Cía',
      provider: 'sandbox',
    });

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/trees/tree-1/connectors/external/search?query=Ana+Mar%C3%ADa+%26+C%C3%ADa&provider=sandbox',
      expect.objectContaining({ method: 'GET' }),
    );
  });
});
