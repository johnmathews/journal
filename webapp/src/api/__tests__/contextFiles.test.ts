import { describe, it, expect, vi, beforeEach } from 'vitest'
import {
  listContextFiles,
  saveContextFile,
  deleteContextFile,
} from '../contextFiles'

vi.mock('../client', () => ({
  apiFetch: vi.fn(),
}))

import { apiFetch } from '../client'
const mockApiFetch = vi.mocked(apiFetch)

describe('context files API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('lists the files with GET /api/users/me/context-files', async () => {
    const payload = {
      files: [],
      max_file_bytes: 32768,
      max_account_bytes: 102400,
    }
    mockApiFetch.mockResolvedValue(payload)

    await expect(listContextFiles()).resolves.toEqual(payload)
    expect(mockApiFetch).toHaveBeenCalledWith('/api/users/me/context-files')
  })

  it('saves a file with PUT, URL-encoding a name with a space', async () => {
    mockApiFetch.mockResolvedValue({})

    await saveContextFile('the navy', '# Navy')

    expect(mockApiFetch).toHaveBeenCalledWith(
      '/api/users/me/context-files/the%20navy',
      { method: 'PUT', body: JSON.stringify({ content: '# Navy' }) },
    )
  })

  it('deletes a file with DELETE', async () => {
    mockApiFetch.mockResolvedValue({ deleted: true })

    await expect(deleteContextFile('places')).resolves.toEqual({
      deleted: true,
    })
    expect(mockApiFetch).toHaveBeenCalledWith(
      '/api/users/me/context-files/places',
      { method: 'DELETE' },
    )
  })
})
