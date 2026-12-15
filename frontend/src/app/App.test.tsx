import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';

function mockHealthPending() {
  vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})));
}

describe('App', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('renders the shell with the initial root card and API health ok', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({ status: 'ok', service: 'tree-api', version: '0.0.1' }),
    } as Response);
    vi.stubGlobal('fetch', fetchMock);

    render(<App />);

    expect(screen.getByTestId('app-shell')).toBeInTheDocument();
    expect(screen.getByTestId('root-card')).toHaveTextContent(
      'Empezá acá — escribí un nombre',
    );

    await waitFor(() => {
      expect(screen.getByTestId('api-health')).toHaveTextContent('ok');
    });

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/health',
      expect.objectContaining({ method: 'GET' }),
    );
  });

  it('shows a discreet offline state when the health check fails', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('network down')));

    render(<App />);

    expect(screen.getByTestId('root-card')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByTestId('api-health')).toHaveTextContent('offline');
    });
  });

  it('keeps the root card visible while health is pending', () => {
    mockHealthPending();

    render(<App />);

    expect(screen.getByTestId('root-card')).toHaveTextContent(
      'Empezá acá — escribí un nombre',
    );
    expect(screen.getByTestId('api-health')).toHaveTextContent('...');
  });
});
