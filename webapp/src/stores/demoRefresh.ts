import { ref } from 'vue'
import { defineStore } from 'pinia'
import { apiFetch } from '@/api/client'
import { reloadPage } from '@/utils/hardNavigate'

// A data route the server closes to a demo account during its nightly
// maintenance window (D3, W16). When it answers again, the window is over.
const PROBE_PATH = '/api/users/me/preferences'

/**
 * The demo account's nightly refresh (W14). The API client turns a 503
 * `demo_refreshing` into `markRefreshing()`, and App.vue then shows only the
 * refreshing page. `check()` probes a data route and reloads the page once
 * it answers, so every view loads fresh data from the restored account.
 */
export const useDemoRefreshStore = defineStore('demoRefresh', () => {
  const refreshing = ref(false)
  const checking = ref(false)

  function markRefreshing(): void {
    refreshing.value = true
  }

  async function check(): Promise<void> {
    // The minute timer and Try again can overlap: one probe, one reload.
    if (checking.value) return
    checking.value = true
    try {
      await apiFetch(PROBE_PATH)
      reloadPage()
    } catch {
      // Still refreshing (or offline): stay on the page and try later.
    } finally {
      checking.value = false
    }
  }

  return { refreshing, checking, markRefreshing, check }
})
