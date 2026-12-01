// Context files: per-account lists of names and words that prime OCR and
// transcription. Routes: GET/PUT/DELETE /api/users/me/context-files[/{name}].
import { apiFetch } from './client'
import type {
  ContextFileDeleteResponse,
  ContextFileItem,
  ContextFilesResponse,
} from '@/types/generated/api'

export type { ContextFileItem, ContextFilesResponse }

const BASE = '/api/users/me/context-files'

function fileUrl(name: string): string {
  return `${BASE}/${encodeURIComponent(name)}`
}

export function listContextFiles(): Promise<ContextFilesResponse> {
  return apiFetch<ContextFilesResponse>(BASE)
}

/** Create or replace one file. */
export function saveContextFile(
  name: string,
  content: string,
): Promise<ContextFileItem> {
  return apiFetch<ContextFileItem>(fileUrl(name), {
    method: 'PUT',
    body: JSON.stringify({ content }),
  })
}

export function deleteContextFile(
  name: string,
): Promise<ContextFileDeleteResponse> {
  return apiFetch<ContextFileDeleteResponse>(fileUrl(name), {
    method: 'DELETE',
  })
}
