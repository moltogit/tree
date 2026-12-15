import { toast } from 'sonner';
import { useMediaStore } from '@/core/state/mediaStore';
import { notifyMediaChanged } from './events';
import { ApiError } from '@/shared/api/http';
import {
  completeMediaUpload,
  createMediaUpload,
  createSourceCitation,
} from '@/shared/api/treeApi';

const IMAGE_EXTENSION = /\.(png|jpe?g|gif|webp|avif|bmp|svg)$/i;

function mediaErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.detail ?? error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function isImageFile(file: File): boolean {
  if (file.type.startsWith('image/')) return true;
  return file.type === '' && IMAGE_EXTENSION.test(file.name);
}

function isPdfFile(file: File): boolean {
  if (file.type === 'application/pdf') return true;
  return file.name.toLowerCase().endsWith('.pdf');
}

function resolveContentType(file: File, image: boolean): string {
  if (file.type) return file.type;
  if (image) return 'image/png';
  if (isPdfFile(file)) return 'application/pdf';
  return 'application/octet-stream';
}

export async function uploadPersonFile(
  treeId: string,
  personId: string,
  file: File,
): Promise<boolean> {
  const image = isImageFile(file);
  const role = image ? 'avatar' : 'document';
  const contentType = resolveContentType(file, image);

  try {
    const ticket = await createMediaUpload(treeId, {
      filename: file.name,
      content_type: contentType,
      size_bytes: file.size,
      person_id: personId,
      role,
    });

    let uploadResponse: Response;
    try {
      uploadResponse = await fetch(ticket.upload_url, {
        method: ticket.method ?? 'PUT',
        headers: ticket.headers,
        body: file,
      });
    } catch {
      throw new Error(
        'No se pudo subir el archivo. Revisá tu conexión e intentá de nuevo.',
      );
    }
    if (!uploadResponse.ok) {
      throw new Error(`No se pudo subir el archivo (estado ${uploadResponse.status}).`);
    }

    const media = await completeMediaUpload(treeId, ticket.media_id, {
      person_id: personId,
      role,
    });
    useMediaStore.getState().upsertMedia(media);

    if (image) {
      toast.success('Foto actualizada');
      notifyMediaChanged();
      return true;
    }

    const source = await createSourceCitation(treeId, {
      person_id: personId,
      media_object_id: media.id,
      title: file.name,
      url: null,
      citation_text: null,
    });
    useMediaStore.getState().upsertSource(source);
    toast.success('Acta adjuntada');
    notifyMediaChanged();
    return true;
  } catch (caught) {
    const message = mediaErrorMessage(
      caught,
      image ? 'No se pudo subir la foto' : 'No se pudo adjuntar el documento',
    );
    toast.error(message, {
      id: `media-upload-error-${personId}`,
      action: {
        label: 'Reintentar',
        onClick: () => {
          void uploadPersonFile(treeId, personId, file);
        },
      },
    });
    return false;
  }
}
