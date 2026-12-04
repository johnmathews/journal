import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createRouter, createWebHistory } from 'vue-router'
import AdminServerView from '../AdminServerView.vue'

vi.mock('@/api/client', () => ({
  apiFetch: vi.fn(),
  ApiRequestError: class ApiRequestError extends Error {
    constructor(
      public status: number,
      public errorCode: string,
      message: string,
    ) {
      super(message)
      this.name = 'ApiRequestError'
    }
  },
}))

vi.mock('@/api/admin', () => ({
  reloadMoodDimensions: vi.fn(),
}))

import { ApiRequestError } from '@/api/client'
import { reloadMoodDimensions } from '@/api/admin'
import type { MoodDimensionsReloadSummary } from '@/types/settings'

const mockReloadMood = vi.mocked(reloadMoodDimensions)

const moodSummary = {
  reloaded: 'mood-dimensions',
  dimension_count: 2,
  dimensions: ['joy_sadness', 'agency'],
  reloaded_at: '2026-05-01T17:42:02Z',
  version: '2',
} satisfies MoodDimensionsReloadSummary

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: { template: '<div/>' } },
    {
      path: '/admin/server',
      name: 'admin-server',
      component: AdminServerView,
    },
  ],
})

function mountView() {
  return mount(AdminServerView, {
    global: {
      plugins: [createPinia(), router],
    },
  })
}

function findReloadButton(
  wrapper: ReturnType<typeof mountView>,
  testid: string,
) {
  const section = wrapper.find(`[data-testid="${testid}"]`)
  return section.find('button')
}

describe('AdminServerView', () => {
  beforeEach(async () => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    router.push('/admin/server')
    await router.isReady()
  })

  it('renders only the mood reload: context files are per account now', () => {
    const wrapper = mountView()
    expect(
      wrapper.find('[data-testid="reload-mood-dimensions"]').exists(),
    ).toBe(true)
    expect(wrapper.find('[data-testid="reload-ocr-context"]').exists()).toBe(
      false,
    )
    expect(
      wrapper.find('[data-testid="reload-transcription-context"]').exists(),
    ).toBe(false)
    expect(wrapper.text()).toContain('Context files need no reload')
  })

  it('triggers mood reload, displays dimension names', async () => {
    mockReloadMood.mockResolvedValue(moodSummary)
    const wrapper = mountView()

    await findReloadButton(wrapper, 'reload-mood-dimensions').trigger('click')
    await flushPromises()

    expect(mockReloadMood).toHaveBeenCalledTimes(1)
    const text = wrapper.find('[data-testid="reload-mood-dimensions"]').text()
    expect(text).toContain('joy_sadness')
    expect(text).toContain('agency')
  })

  it('shows API error message on ApiRequestError', async () => {
    mockReloadMood.mockRejectedValue(
      new ApiRequestError(
        409,
        'reload_unavailable',
        'mood scoring is disabled',
      ),
    )
    const wrapper = mountView()

    await findReloadButton(wrapper, 'reload-mood-dimensions').trigger('click')
    await flushPromises()

    expect(
      wrapper.find('[data-testid="reload-mood-dimensions"]').text(),
    ).toContain('mood scoring is disabled')
  })

  it('shows generic fallback error on non-ApiRequestError', async () => {
    mockReloadMood.mockRejectedValue(new TypeError('network down'))
    const wrapper = mountView()

    await findReloadButton(wrapper, 'reload-mood-dimensions').trigger('click')
    await flushPromises()

    expect(
      wrapper.find('[data-testid="reload-mood-dimensions"]').text(),
    ).toContain('Failed to reload mood dimensions')
  })

  it('disables button while a reload is in flight', async () => {
    let resolveFn!: (v: typeof moodSummary) => void
    mockReloadMood.mockReturnValue(
      new Promise((resolve) => {
        resolveFn = resolve
      }),
    )
    const wrapper = mountView()
    const btn = findReloadButton(wrapper, 'reload-mood-dimensions')

    await btn.trigger('click')
    expect((btn.element as HTMLButtonElement).disabled).toBe(true)
    expect(btn.text()).toContain('Reloading')

    resolveFn(moodSummary)
    await flushPromises()
    expect((btn.element as HTMLButtonElement).disabled).toBe(false)
  })

  it('clears a stale error when a subsequent reload succeeds', async () => {
    mockReloadMood.mockRejectedValueOnce(
      new ApiRequestError(500, 'internal', 'oops'),
    )
    const wrapper = mountView()
    const btn = findReloadButton(wrapper, 'reload-mood-dimensions')

    await btn.trigger('click')
    await flushPromises()
    expect(
      wrapper.find('[data-testid="reload-mood-dimensions"]').text(),
    ).toContain('oops')

    mockReloadMood.mockResolvedValueOnce(moodSummary)
    await btn.trigger('click')
    await flushPromises()
    expect(
      wrapper.find('[data-testid="reload-mood-dimensions"]').text(),
    ).not.toContain('oops')
  })
})
