import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import DemoRefreshingView from '../DemoRefreshingView.vue'
import { useDemoRefreshStore } from '@/stores/demoRefresh'

describe('DemoRefreshingView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.useFakeTimers()
  })
  afterEach(() => vi.useRealTimers())

  function mountIt() {
    const store = useDemoRefreshStore()
    const check = vi.spyOn(store, 'check').mockResolvedValue()
    const wrapper = mount(DemoRefreshingView)
    return { wrapper, check }
  }

  it('says what is happening and that the visitor stays signed in', () => {
    const { wrapper } = mountIt()
    expect(wrapper.find('h1').text()).toBe('This demo is refreshing')
    expect(wrapper.text()).toContain('You stay signed in.')
    expect(wrapper.text()).toContain(
      'This page also checks by itself every minute.',
    )
  })

  it('checks again on Try again', async () => {
    const { wrapper, check } = mountIt()
    await wrapper.find('[data-testid="demo-refreshing-retry"]').trigger('click')
    expect(check).toHaveBeenCalledTimes(1)
  })

  it('checks by itself every minute, and stops when it leaves', () => {
    const { wrapper, check } = mountIt()
    vi.advanceTimersByTime(59_000)
    expect(check).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1_000)
    expect(check).toHaveBeenCalledTimes(1)
    vi.advanceTimersByTime(60_000)
    expect(check).toHaveBeenCalledTimes(2)

    wrapper.unmount()
    vi.advanceTimersByTime(120_000)
    expect(check).toHaveBeenCalledTimes(2)
  })
})
