import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import DemoBanner from '../DemoBanner.vue'
import { useAuthStore } from '@/stores/auth'

function mountAs(isDemo: boolean | null) {
  const pinia = createPinia()
  setActivePinia(pinia)
  if (isDemo !== null) {
    useAuthStore().user = {
      id: 2,
      email: 'pepys@demo.invalid',
      display_name: 'Samuel Pepys',
      is_admin: false,
      is_active: true,
      email_verified: true,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
      is_demo: isDemo,
    }
  }
  return mount(DemoBanner, { global: { plugins: [pinia] } })
}

describe('DemoBanner', () => {
  it('tells a demo visitor the login is shared and resets nightly', () => {
    const banner = mountAs(true).find('[data-testid="demo-banner"]')
    expect(banner.text()).toBe(
      'Demo account. Other visitors use it too. It resets at 3am Amsterdam time.',
    )
    expect(banner.classes()).toContain('bg-accent-tint')
  })

  it('is absent for an ordinary account and when signed out', () => {
    expect(mountAs(false).find('[data-testid="demo-banner"]').exists()).toBe(
      false,
    )
    expect(mountAs(null).find('[data-testid="demo-banner"]').exists()).toBe(
      false,
    )
  })
})
