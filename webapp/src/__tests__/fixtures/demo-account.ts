import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { useAuthStore } from '@/stores/auth'

/**
 * A fresh, active Pinia whose auth store is signed in as a demo account.
 * Mount the view under test with it to see demo mode (W21: read-only).
 */
export function demoPinia(): Pinia {
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().user = {
    id: 2,
    email: 'pepys@demo.invalid',
    display_name: 'Samuel Pepys',
    is_admin: false,
    is_active: true,
    email_verified: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    is_demo: true,
  }
  return pinia
}
