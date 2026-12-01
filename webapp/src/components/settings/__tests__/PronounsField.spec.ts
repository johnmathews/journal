import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import PronounsField from '../PronounsField.vue'
import { useAuthStore } from '@/stores/auth'

const mockFetch = vi.fn()
const mockUpdate = vi.fn()

vi.mock('@/api/preferences', () => ({
  fetchPreferences: (...a: unknown[]) => mockFetch(...a),
  updatePreferences: (...a: unknown[]) => mockUpdate(...a),
}))

async function mountIt(
  prefs: Record<string, unknown>,
  opts: { demo?: boolean; name?: string } = {},
): Promise<VueWrapper> {
  mockFetch.mockResolvedValue({ preferences: prefs })
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().user = {
    id: 3,
    email: 'dorothy@example.com',
    display_name: opts.name ?? 'Dorothy Wordsworth',
    is_admin: false,
    is_active: true,
    email_verified: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    is_demo: opts.demo ?? false,
  }
  const w = mount(PronounsField, { global: { plugins: [pinia] } })
  await flushPromises()
  return w
}

const radio = (w: VueWrapper, p: string) =>
  w.find<HTMLInputElement>(`[data-testid="pronouns-${p}"]`)

describe('PronounsField', () => {
  beforeEach(() => vi.clearAllMocks())

  it('checks the saved pronouns and writes the sample with them', async () => {
    const w = await mountIt({ author_pronouns: 'she' })

    expect(radio(w, 'she').element.checked).toBe(true)
    expect(w.find('[data-testid="pronouns-sample"]').text()).toContain(
      'Dorothy walked',
    )
    expect(w.find('[data-testid="pronouns-sample"]').text()).toContain('She ')
  })

  it('treats unset pronouns as they', async () => {
    const w = await mountIt({})

    expect(radio(w, 'they').element.checked).toBe(true)
    expect(w.find('[data-testid="pronouns-sample"]').text()).toContain('They ')
  })

  it('saves a pick straight away and says so', async () => {
    mockUpdate.mockResolvedValue({ preferences: { author_pronouns: 'he' } })
    const w = await mountIt(
      { author_pronouns: 'she' },
      { name: 'Samuel Pepys' },
    )

    await radio(w, 'he').setValue(true)
    await flushPromises()

    expect(mockUpdate).toHaveBeenCalledWith({ author_pronouns: 'he' })
    expect(w.find('[data-testid="pronouns-saved"]').exists()).toBe(true)
    expect(w.find('[data-testid="pronouns-sample"]').text()).toContain(
      'Samuel walked',
    )
    expect(w.find('[data-testid="pronouns-sample"]').text()).toContain('He ')
  })

  it('goes back to the saved pick when the save fails', async () => {
    mockUpdate.mockRejectedValue(new Error('offline'))
    const w = await mountIt({ author_pronouns: 'she' })

    await radio(w, 'they').setValue(true)
    await flushPromises()

    expect(radio(w, 'she').element.checked).toBe(true)
    expect(w.find('[data-testid="pronouns-error"]').text()).toContain(
      'Could not save',
    )
  })

  it('is locked in a demo account', async () => {
    const w = await mountIt({ author_pronouns: 'he' }, { demo: true })

    for (const p of ['she', 'he', 'they']) {
      expect(radio(w, p).attributes('disabled')).toBeDefined()
    }
    expect(radio(w, 'he').element.checked).toBe(true)
  })

  it('lets the latest pick win when an older save fails late', async () => {
    let failFirst!: (e: Error) => void
    mockUpdate
      .mockImplementationOnce(
        () => new Promise((_, reject) => (failFirst = reject)),
      )
      .mockResolvedValueOnce({ preferences: { author_pronouns: 'he' } })
    const w = await mountIt({ author_pronouns: 'they' })

    await radio(w, 'she').setValue(true)
    await radio(w, 'he').setValue(true)
    await flushPromises()
    failFirst(new Error('offline'))
    await flushPromises()

    expect(radio(w, 'he').element.checked).toBe(true)
    expect(w.find('[data-testid="pronouns-error"]').exists()).toBe(false)
  })

  it('does not let a slow first load undo a pick', async () => {
    let answer!: (v: unknown) => void
    mockFetch.mockImplementation(() => new Promise((r) => (answer = r)))
    mockUpdate.mockResolvedValue({ preferences: { author_pronouns: 'he' } })
    const pinia = createPinia()
    setActivePinia(pinia)
    const w = mount(PronounsField, { global: { plugins: [pinia] } })

    await radio(w, 'he').setValue(true)
    await flushPromises()
    answer({ preferences: { author_pronouns: 'she' } })
    await flushPromises()

    expect(radio(w, 'he').element.checked).toBe(true)
  })
})
