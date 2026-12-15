import { toast } from 'sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useMediaStore, type MediaObject, type SourceCitation } from '@/core/state/mediaStore';
import {
  completeMediaUpload,
  createMediaUpload,
  createSourceCitation,
  type MediaUploadTicket,
} from '@/shared/api/treeApi';
import { uploadPersonFile } from '../actions';

vi.mock('@/shared/api/treeApi', () => ({
  createMediaUpload: vi.fn(),
  completeMediaUpload: vi.fn(),
  createSourceCitation: vi.fn(),
}));

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

const createMediaUploadMock = vi.mocked(createMediaUpload);
const completeMediaUploadMock = vi.mocked(completeMediaUpload);
const createSourceCitationMock = vi.mocked(createSourceCitation);
const toastSuccessMock = vi.mocked(toast.success);
const toastErrorMock = vi.mocked(toast.error);

const TICKET: MediaUploadTicket = {
  media_id: 'media-1',
  upload_url: 'https://s3.example/upload/media-1',
  method: 'PUT',
  headers: { 'Content-Type': 'image/png' },
  expires_at: '2026-01-01T01:00:00Z',
};

function makeMedia(overrides: Partial<MediaObject> = {}): MediaObject {
  return {
    id: 'media-1',
    tree_id: 'tree-1',
    person_id: 'person-1',
    role: 'avatar',
    filename: 'foto.png',
    content_type: 'image/png',
    size_bytes: 4,
    created_at: '2026-01-01T00:00:00Z',
    content_url: '/api/v1/media/media-1/content',
    ...overrides,
  };
}

describe('uploadPersonFile', () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    useMediaStore.getState().reset();
    fetchMock.mockResolvedValue({ ok: true, status: 200 } as Response);
    vi.stubGlobal('fetch', fetchMock);
    createMediaUploadMock.mockResolvedValue(TICKET);
    completeMediaUploadMock.mockResolvedValue(makeMedia());
    createSourceCitationMock.mockResolvedValue({
      id: 'source-1',
      tree_id: 'tree-1',
      person_id: 'person-1',
      media_object_id: 'media-1',
      title: 'acta.pdf',
      url: null,
      citation_text: null,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('uploads an image through ticket -> PUT -> complete and stores the avatar', async () => {
    const file = new File(['foto'], 'foto.png', { type: 'image/png' });

    const result = await uploadPersonFile('tree-1', 'person-1', file);

    expect(result).toBe(true);
    expect(createMediaUploadMock).toHaveBeenCalledWith('tree-1', {
      filename: 'foto.png',
      content_type: 'image/png',
      size_bytes: file.size,
      person_id: 'person-1',
      role: 'avatar',
    });
    expect(fetchMock).toHaveBeenCalledWith(TICKET.upload_url, {
      method: 'PUT',
      headers: TICKET.headers,
      body: file,
    });
    expect(completeMediaUploadMock).toHaveBeenCalledWith('tree-1', 'media-1', {
      person_id: 'person-1',
      role: 'avatar',
    });
    expect(useMediaStore.getState().media).toHaveLength(1);
    expect(useMediaStore.getState().media[0]?.id).toBe('media-1');
    expect(toastSuccessMock).toHaveBeenCalledWith('Foto actualizada');
    expect(createSourceCitationMock).not.toHaveBeenCalled();
  });

  it('uploads a PDF as document and attaches a source citation', async () => {
    const pdf = new File(['%PDF-1.4'], 'acta.pdf', { type: 'application/pdf' });
    createMediaUploadMock.mockResolvedValue({
      ...TICKET,
      media_id: 'media-doc',
      upload_url: 'https://s3.example/upload/media-doc',
    });
    const docMedia = makeMedia({
      id: 'media-doc',
      role: 'document',
      filename: 'acta.pdf',
      content_type: 'application/pdf',
    });
    completeMediaUploadMock.mockResolvedValue(docMedia);
    const source: SourceCitation = {
      id: 'source-1',
      tree_id: 'tree-1',
      person_id: 'person-1',
      media_object_id: 'media-doc',
      title: 'acta.pdf',
      url: null,
      citation_text: null,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    };
    createSourceCitationMock.mockResolvedValue(source);

    const result = await uploadPersonFile('tree-1', 'person-1', pdf);

    expect(result).toBe(true);
    expect(createMediaUploadMock).toHaveBeenCalledWith('tree-1', {
      filename: 'acta.pdf',
      content_type: 'application/pdf',
      size_bytes: pdf.size,
      person_id: 'person-1',
      role: 'document',
    });
    expect(completeMediaUploadMock).toHaveBeenCalledWith('tree-1', 'media-doc', {
      person_id: 'person-1',
      role: 'document',
    });
    expect(createSourceCitationMock).toHaveBeenCalledWith('tree-1', {
      person_id: 'person-1',
      media_object_id: 'media-doc',
      title: 'acta.pdf',
      url: null,
      citation_text: null,
    });
    expect(useMediaStore.getState().media[0]?.role).toBe('document');
    expect(useMediaStore.getState().sources).toEqual([source]);
    expect(toastSuccessMock).toHaveBeenCalledWith('Acta adjuntada');
  });

  it('shows a clear toast and does not complete when the PUT fails', async () => {
    fetchMock.mockRejectedValueOnce(new Error('CORS'));
    const file = new File(['foto'], 'foto.png', { type: 'image/png' });

    const result = await uploadPersonFile('tree-1', 'person-1', file);

    expect(result).toBe(false);
    expect(completeMediaUploadMock).not.toHaveBeenCalled();
    expect(useMediaStore.getState().media).toHaveLength(0);
    expect(toastErrorMock).toHaveBeenCalledWith(
      expect.stringMatching(/No se pudo subir el archivo/),
      expect.objectContaining({ action: expect.objectContaining({ label: 'Reintentar' }) }),
    );
  });
});
