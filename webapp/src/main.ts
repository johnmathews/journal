import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'
import { setDemoRefreshingHandler, setUnauthorizedHandler } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { useDemoRefreshStore } from '@/stores/demoRefresh'

import './assets/main.css'

const app = createApp(App)
const pinia = createPinia()

app.use(pinia)
app.use(router)

// Register global 401 handler. When a non-auth API call returns 401
// the session has expired: reload the app on the sign-in page, which also
// empties every store. With nobody signed in, just route there.
const authStore = useAuthStore()
setUnauthorizedHandler(() => {
  if (!authStore.expireSession()) {
    router.push({ name: 'login', query: { expired: '1' } })
  }
})

// A demo account inside its nightly refresh: show the refreshing page.
const demoRefresh = useDemoRefreshStore()
setDemoRefreshingHandler(() => demoRefresh.markRefreshing())

app.mount('#app')
