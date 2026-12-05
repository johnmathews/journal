import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createRouter, createWebHistory } from 'vue-router'
import LoginView from '../LoginView.vue'
import { useAuthStore } from '@/stores/auth'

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

import { apiFetch } from '@/api/client'
const mockApiFetch = vi.mocked(apiFetch)

function createTestRouter(initialRoute = '/login') {
  const router = createRouter({
    history: createWebHistory(),
    routes: [
      { path: '/', name: 'dashboard', component: { template: '<div/>' } },
      { path: '/login', name: 'login', component: LoginView },
      {
        path: '/register',
        name: 'register',
        component: { template: '<div/>' },
      },
      {
        path: '/forgot-password',
        name: 'forgot-password',
        component: { template: '<div/>' },
      },
    ],
  })
  router.push(initialRoute)
  return router
}

function mountComponent(router: ReturnType<typeof createTestRouter>) {
  return mount(LoginView, {
    global: {
      plugins: [createPinia(), router],
    },
  })
}

describe('LoginView', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    // Default: registration disabled (config endpoint returns false)
    mockApiFetch.mockResolvedValue({
      registration_enabled: false,
      demo_accounts: [],
    })
  })

  it('renders email and password fields', async () => {
    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)

    expect(wrapper.find('#login-email').exists()).toBe(true)
    expect(wrapper.find('#login-password').exists()).toBe(true)
  })

  it('renders the Sign in heading, in sentence case', async () => {
    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)

    expect(wrapper.find('h1').text()).toBe('Sign in')
    expect(wrapper.find('button[type="submit"]').text()).toBe('Sign in')
  })

  it('submits form and calls auth store login', async () => {
    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)
    const authStore = useAuthStore()

    const loginSpy = vi.spyOn(authStore, 'login').mockResolvedValue()

    await wrapper.find('#login-email').setValue('test@example.com')
    await wrapper.find('#login-password').setValue('password123')
    await wrapper.find('form').trigger('submit')

    expect(loginSpy).toHaveBeenCalledWith({
      email: 'test@example.com',
      password: 'password123',
    })
  })

  it('shows error when login fails', async () => {
    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)
    const authStore = useAuthStore()

    authStore.error = 'Invalid credentials'
    await wrapper.vm.$nextTick()

    expect(wrapper.text()).toContain('Invalid credentials')
  })

  it('shows register link when registration is enabled', async () => {
    mockApiFetch.mockResolvedValue({ registration_enabled: true })

    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)
    await flushPromises()

    expect(wrapper.text()).toContain('Register')
    expect(wrapper.text()).toContain("Don't have an account?")
  })

  it('hides register link when registration is disabled', async () => {
    mockApiFetch.mockResolvedValue({ registration_enabled: false })

    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)
    await flushPromises()

    expect(wrapper.text()).not.toContain("Don't have an account?")
  })

  it('shows session expired banner when ?expired=1 query param', async () => {
    const router = createTestRouter('/login?expired=1')
    await router.isReady()
    const wrapper = mountComponent(router)

    expect(wrapper.text()).toContain('Your session has expired')
  })

  it('does not show session expired banner without query param', async () => {
    const router = createTestRouter('/login')
    await router.isReady()
    const wrapper = mountComponent(router)

    expect(wrapper.text()).not.toContain('Your session has expired')
  })

  it('shows forgot password link', async () => {
    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)

    expect(wrapper.text()).toContain('Forgot password?')
  })

  it('disables submit button while loading', async () => {
    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)
    const authStore = useAuthStore()

    authStore.loading = true
    await wrapper.vm.$nextTick()

    const button = wrapper.find('button[type="submit"]')
    expect((button.element as HTMLButtonElement).disabled).toBe(true)
    expect(button.text()).toBe('Signing in...')
  })

  it('hides register link when config fetch fails', async () => {
    mockApiFetch.mockRejectedValue(new Error('Fetch failed'))

    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)
    await flushPromises()

    expect(wrapper.text()).not.toContain("Don't have an account?")
  })

  // 2026-12-05: the server was down for seven hours and this page showed a
  // plain form with no demo button and no sign of trouble.
  it('says the server is unreachable when config fetch fails', async () => {
    mockApiFetch.mockRejectedValue(new Error('HTTP 502'))

    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)
    await flushPromises()

    const notice = wrapper.find('[data-testid="server-unreachable"]')
    expect(notice.exists()).toBe(true)
    expect(notice.attributes('role')).toBe('alert')
    expect(notice.text()).toBe(
      "Couldn't reach the server, so you can't sign in right now. Reload the page in a few minutes to try again.",
    )
  })

  it('shows no unreachable notice when config loads', async () => {
    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)
    await flushPromises()

    expect(wrapper.find('[data-testid="server-unreachable"]').exists()).toBe(
      false,
    )
  })

  it('clears error on email input focus', async () => {
    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)
    const authStore = useAuthStore()

    authStore.error = 'Some error'
    await wrapper.vm.$nextTick()

    const clearSpy = vi.spyOn(authStore, 'clearError')
    await wrapper.find('#login-email').trigger('focus')

    expect(clearSpy).toHaveBeenCalled()
  })

  it('clears error on password input focus', async () => {
    const router = createTestRouter()
    await router.isReady()
    const wrapper = mountComponent(router)
    const authStore = useAuthStore()

    authStore.error = 'Some error'
    await wrapper.vm.$nextTick()

    const clearSpy = vi.spyOn(authStore, 'clearError')
    await wrapper.find('#login-password').trigger('focus')

    expect(clearSpy).toHaveBeenCalled()
  })

  describe('Try the demo', () => {
    const demoConfig = {
      registration_enabled: false,
      demo_accounts: [
        { corpus: 'pepys', name: 'Samuel Pepys' },
        { corpus: 'dorothy', name: 'Dorothy Wordsworth' },
      ],
    }

    async function mountWithDemos(initialRoute = '/login') {
      mockApiFetch.mockResolvedValue(demoConfig)
      const router = createTestRouter(initialRoute)
      await router.isReady()
      const wrapper = mountComponent(router)
      await flushPromises()
      return { router, wrapper }
    }

    it('is absent when the server offers no demo accounts', async () => {
      const router = createTestRouter()
      await router.isReady()
      const wrapper = mountComponent(router)
      await flushPromises()

      expect(wrapper.find('[data-testid="try-demo"]').exists()).toBe(false)
    })

    it('is absent when the config omits demo_accounts', async () => {
      mockApiFetch.mockResolvedValue({ registration_enabled: false })
      const router = createTestRouter()
      await router.isReady()
      const wrapper = mountComponent(router)
      await flushPromises()

      expect(wrapper.find('[data-testid="try-demo"]').exists()).toBe(false)
    })

    it('shows one closed button, and the diarists once pressed', async () => {
      const { wrapper } = await mountWithDemos()
      const button = wrapper.find('[data-testid="try-demo"]')

      expect(button.text()).toBe('Try the demo')
      expect(button.attributes('aria-expanded')).toBe('false')
      // aria-controls never names an element that isn't there.
      expect(button.attributes('aria-controls')).toBeUndefined()
      expect(wrapper.find('[data-testid="demo-choices"]').exists()).toBe(false)

      await button.trigger('click')

      expect(button.attributes('aria-expanded')).toBe('true')
      const choices = wrapper.find('[data-testid="demo-choices"]')
      expect(choices.exists()).toBe(true)
      expect(button.attributes('aria-controls')).toBe(choices.attributes('id'))
      const pepys = wrapper.find('[data-testid="demo-choice-pepys"]')
      expect(pepys.text()).toContain('Samuel Pepys')
      expect(pepys.text()).toContain('London, 1660 to 1669')
      const dorothy = wrapper.find('[data-testid="demo-choice-dorothy"]')
      expect(dorothy.text()).toContain('Dorothy Wordsworth')
      expect(dorothy.text()).toContain('The Lake District, 1798 to 1803')
      expect(wrapper.text()).toContain(
        'Read only. Other visitors use it too. It resets at 3am Amsterdam time.',
      )

      await button.trigger('click')
      expect(wrapper.find('[data-testid="demo-choices"]').exists()).toBe(false)
    })

    it('shows just the name for a diary it has no line for', async () => {
      mockApiFetch.mockResolvedValue({
        registration_enabled: false,
        demo_accounts: [{ corpus: 'barbellion', name: 'W. N. P. Barbellion' }],
      })
      const router = createTestRouter()
      await router.isReady()
      const wrapper = mountComponent(router)
      await flushPromises()
      await wrapper.find('[data-testid="try-demo"]').trigger('click')

      const choice = wrapper.find('[data-testid="demo-choice-barbellion"]')
      expect(choice.text()).toBe('W. N. P. Barbellion')
    })

    it('opens the chosen diary and goes to the dashboard', async () => {
      const { router, wrapper } = await mountWithDemos()
      const authStore = useAuthStore()
      const demoSpy = vi.spyOn(authStore, 'loginAsDemo').mockResolvedValue()
      const pushSpy = vi.spyOn(router, 'push')

      await wrapper.find('[data-testid="try-demo"]').trigger('click')
      await wrapper.find('[data-testid="demo-choice-dorothy"]').trigger('click')
      await flushPromises()

      expect(demoSpy).toHaveBeenCalledWith('dorothy')
      expect(pushSpy).toHaveBeenCalledWith({ name: 'dashboard' })
    })

    it('follows ?redirect after opening a diary', async () => {
      const { router, wrapper } = await mountWithDemos(
        '/login?redirect=/entries',
      )
      const authStore = useAuthStore()
      vi.spyOn(authStore, 'loginAsDemo').mockResolvedValue()
      const pushSpy = vi.spyOn(router, 'push')

      await wrapper.find('[data-testid="try-demo"]').trigger('click')
      await wrapper.find('[data-testid="demo-choice-pepys"]').trigger('click')
      await flushPromises()

      expect(pushSpy).toHaveBeenCalledWith('/entries')
    })

    it('stays on the page when the demo does not open', async () => {
      const { router, wrapper } = await mountWithDemos()
      const authStore = useAuthStore()
      vi.spyOn(authStore, 'loginAsDemo').mockRejectedValue(new Error('nope'))
      const pushSpy = vi.spyOn(router, 'push')

      await wrapper.find('[data-testid="try-demo"]').trigger('click')
      await wrapper.find('[data-testid="demo-choice-pepys"]').trigger('click')
      await flushPromises()

      expect(pushSpy).not.toHaveBeenCalled()
    })

    it('disables the diarists while signing in', async () => {
      const { wrapper } = await mountWithDemos()
      const authStore = useAuthStore()
      await wrapper.find('[data-testid="try-demo"]').trigger('click')

      authStore.loading = true
      await wrapper.vm.$nextTick()

      const pepys = wrapper.find('[data-testid="demo-choice-pepys"]')
      expect((pepys.element as HTMLButtonElement).disabled).toBe(true)
    })
  })
})
