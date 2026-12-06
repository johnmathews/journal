import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises, enableAutoUnmount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createRouter, createWebHistory } from 'vue-router'
import CreateEntryView from '../CreateEntryView.vue'
import { demoPinia } from '@/__tests__/fixtures/demo-account'
import { useEntriesStore } from '@/stores/entries'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/entries/new',
      name: 'create-entry',
      component: CreateEntryView,
    },
    {
      path: '/entries/:id',
      name: 'entry-detail',
      component: { template: '<div />' },
    },
  ],
})

function mountView(pinia = createPinia()) {
  return mount(CreateEntryView, {
    global: {
      plugins: [pinia, router],
      stubs: {
        TextEntryPanel: {
          template: '<div data-testid="text-entry-panel" />',
          props: ['entryDate'],
          emits: ['created'],
        },
        FileUploadPanel: {
          template: '<div data-testid="file-upload-panel" />',
          props: ['entryDate'],
          emits: ['created', 'submitted'],
        },
      },
    },
  })
}

describe('CreateEntryView', () => {
  enableAutoUnmount(beforeEach)

  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('renders the heading', () => {
    const wrapper = mountView()
    expect(wrapper.find('h1').text()).toBe('New Journal Entry')
  })

  it('renders with "Upload Files" tab active by default', () => {
    const wrapper = mountView()
    const buttons = wrapper.findAll('button')
    const uploadTab = buttons.find((b) => b.text() === 'Upload Files')
    expect(uploadTab).toBeDefined()
    // Active tab has shadow-sm class
    expect(uploadTab!.classes()).toContain('shadow-sm')

    // FileUploadPanel should be rendered
    expect(wrapper.find('[data-testid="file-upload-panel"]').exists()).toBe(
      true,
    )
    // Others should not
    expect(wrapper.find('[data-testid="text-entry-panel"]').exists()).toBe(
      false,
    )
  })

  describe('date picker', () => {
    // Just after midnight in Amsterdam the UTC date is still yesterday;
    // the default must be the local date. TZ is set here so the test also
    // bites on a UTC machine (CI); Node re-reads it when it changes.
    const originalTz = process.env.TZ
    beforeEach(() => {
      process.env.TZ = 'Europe/Amsterdam'
      vi.useFakeTimers({ toFake: ['Date'] })
      // 00:30 CET on Mon 7 Dec 2026 is 23:30 UTC on Sun 6 Dec.
      vi.setSystemTime(new Date('2026-12-06T23:30:00Z'))
    })
    afterEach(() => {
      vi.useRealTimers()
      process.env.TZ = originalTz
    })

    it('defaults to the local date, even just after midnight', () => {
      expect(new Date().getDate()).toBe(7) // the zone took effect
      const wrapper = mountView()
      const dateInput = wrapper.find('input[type="date"]')
      expect(dateInput.exists()).toBe(true)
      expect((dateInput.element as HTMLInputElement).value).toBe('2026-12-07')
    })
  })

  it('switching to "Write Entry" tab shows TextEntryPanel', async () => {
    const wrapper = mountView()
    const buttons = wrapper.findAll('button')
    const writeTab = buttons.find((b) => b.text() === 'Write Entry')
    expect(writeTab).toBeDefined()

    await writeTab!.trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-testid="text-entry-panel"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="file-upload-panel"]').exists()).toBe(
      false,
    )
  })

  it('switching to "Upload Files" tab shows FileUploadPanel', async () => {
    const wrapper = mountView()
    // Switch away first
    const buttons = wrapper.findAll('button')
    const writeTab = buttons.find((b) => b.text() === 'Write Entry')
    await writeTab!.trigger('click')
    await flushPromises()

    // Switch back
    const uploadTab = wrapper
      .findAll('button')
      .find((b) => b.text() === 'Upload Files')
    await uploadTab!.trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-testid="file-upload-panel"]').exists()).toBe(
      true,
    )
    expect(wrapper.find('[data-testid="text-entry-panel"]').exists()).toBe(
      false,
    )
  })

  it('shows error when entriesStore.createError is set', async () => {
    const wrapper = mountView()
    const store = useEntriesStore()

    // Initially no error
    expect(wrapper.text()).not.toContain('Something went wrong')

    store.createError = 'Something went wrong'
    await flushPromises()
    await wrapper.vm.$nextTick()

    expect(wrapper.text()).toContain('Something went wrong')
  })

  it('does not show error banner when createError is null', () => {
    const wrapper = mountView()
    const errorDivs = wrapper.findAll('.text-red-700')
    expect(errorDivs).toHaveLength(0)
  })

  it('navigates to entry-detail when child emits created', async () => {
    const wrapper = mountView()
    const pushSpy = vi.spyOn(router, 'push')

    // FileUploadPanel stub is rendered by default
    const panel = wrapper.find('[data-testid="file-upload-panel"]')
    expect(panel.exists()).toBe(true)

    // Call the handleCreated function via the component instance
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const vm = wrapper.vm as any
    vm.handleCreated(42)
    await flushPromises()

    expect(pushSpy).toHaveBeenCalledWith({
      name: 'entry-detail',
      params: { id: '42' },
    })
  })

  it('renders the file upload panel by default', () => {
    const wrapper = mountView()
    expect(wrapper.find('[data-testid="file-upload-panel"]').exists()).toBe(
      true,
    )
    expect(wrapper.find('[data-testid="text-entry-panel"]').exists()).toBe(
      false,
    )
  })

  it('renders all three tab buttons', () => {
    const wrapper = mountView()
    const buttons = wrapper.findAll('button')
    const tabLabels = buttons.map((b) => b.text())
    expect(tabLabels).toContain('Upload Files')
    expect(tabLabels).toContain('Write Entry')
    expect(tabLabels).toContain('Record Voice')
  })
})

describe('CreateEntryView in a demo account', () => {
  it('locks the date and every way to add an entry', () => {
    const wrapper = mountView(demoPinia())
    expect(
      wrapper.find('[data-testid="create-entry-locked"]').text(),
    ).toContain('locked in the demo account')
    for (const id of ['create-entry-date-fieldset', 'create-entry-panels']) {
      const fieldset = wrapper.find(`[data-testid="${id}"]`)
      expect(fieldset.attributes('disabled')).toBeDefined()
      expect(fieldset.classes()).toContain('opacity-50')
    }
  })

  it('leaves the page open in a normal account', () => {
    const wrapper = mountView()
    expect(wrapper.find('[data-testid="create-entry-locked"]').exists()).toBe(
      false,
    )
    expect(
      wrapper
        .find('[data-testid="create-entry-panels"]')
        .attributes('disabled'),
    ).toBeUndefined()
  })
})
