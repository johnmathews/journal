import { describe, it, expect, vi, beforeEach } from 'vitest'
import { reloadMoodDimensions } from '../admin'

vi.mock('../client', () => ({
  apiFetch: vi.fn(),
}))

import { apiFetch } from '../client'
const mockApiFetch = vi.mocked(apiFetch)

describe('admin API', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('reloadMoodDimensions calls POST /api/admin/reload/mood-dimensions', async () => {
    const payload = {
      reloaded: 'mood-dimensions',
      dimension_count: 2,
      dimensions: ['valence', 'energy'],
      reloaded_at: '2026-06-10T12:00:00Z',
    }
    mockApiFetch.mockResolvedValue(payload)

    const result = await reloadMoodDimensions()

    expect(mockApiFetch).toHaveBeenCalledWith(
      '/api/admin/reload/mood-dimensions',
      { method: 'POST' },
    )
    expect(result).toEqual(payload)
  })

  it('propagates rejections from apiFetch', async () => {
    const failure = new Error('admin reload failed')
    mockApiFetch.mockRejectedValue(failure)

    await expect(reloadMoodDimensions()).rejects.toThrow('admin reload failed')
  })
})
