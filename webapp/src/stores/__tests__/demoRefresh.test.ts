import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useDemoRefreshStore } from '../demoRefresh'

vi.mock('@/api/client', () => ({ apiFetch: vi.fn() }))
vi.mock('@/utils/hardNavigate', () => ({
  hardNavigate: vi.fn(),
  reloadPage: vi.fn(),
}))

import { apiFetch } from '@/api/client'
import { reloadPage } from '@/utils/hardNavigate'

describe('demo refresh store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('turns the refreshing page on', () => {
    const store = useDemoRefreshStore()
    store.markRefreshing()
    expect(store.refreshing).toBe(true)
  })

  it('reloads the page once a data route answers again', async () => {
    vi.mocked(apiFetch).mockResolvedValue({ preferences: {} })
    const store = useDemoRefreshStore()
    store.markRefreshing()

    await store.check()

    expect(apiFetch).toHaveBeenCalledWith('/api/users/me/preferences')
    expect(reloadPage).toHaveBeenCalled()
  })

  it('stays on the refreshing page while the demo is still refreshing', async () => {
    vi.mocked(apiFetch).mockRejectedValue(new Error('503'))
    const store = useDemoRefreshStore()
    store.markRefreshing()

    await store.check()

    expect(reloadPage).not.toHaveBeenCalled()
    expect(store.refreshing).toBe(true)
    expect(store.checking).toBe(false)
  })

  it('runs one check at a time', async () => {
    let answer!: (v: unknown) => void
    vi.mocked(apiFetch).mockImplementation(
      () => new Promise((r) => (answer = r)),
    )
    const store = useDemoRefreshStore()

    const first = store.check()
    const second = store.check()
    answer({ preferences: {} })
    await Promise.all([first, second])

    expect(apiFetch).toHaveBeenCalledTimes(1)
    expect(reloadPage).toHaveBeenCalledTimes(1)
  })
})
