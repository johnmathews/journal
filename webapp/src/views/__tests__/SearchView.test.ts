import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises, enableAutoUnmount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createRouter, createWebHistory } from 'vue-router'
import SearchView from '../SearchView.vue'
import { demoPinia } from '@/__tests__/fixtures/demo-account'

vi.mock('@/api/search', () => ({
  searchEntries: vi.fn(),
  answerQuestion: vi.fn(),
}))

vi.mock('@/api/conversations', () => ({
  createConversation: vi.fn(),
  listConversations: vi.fn(),
  getConversation: vi.fn(),
  sendMessage: vi.fn(),
  deleteConversation: vi.fn(),
}))

import { searchEntries, answerQuestion } from '@/api/search'
const mockSearch = vi.mocked(searchEntries)
const mockAnswer = vi.mocked(answerQuestion)

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/search', name: 'search', component: SearchView },
    {
      path: '/entries/:id',
      name: 'entry-detail',
      component: { template: '<div />' },
    },
    {
      path: '/conversations/:id',
      name: 'conversation',
      component: { template: '<div />' },
    },
  ],
})

function mountView(pinia = createPinia()) {
  return mount(SearchView, {
    global: {
      plugins: [pinia, router],
    },
  })
}

interface ItemOpts {
  entry_id?: number
  entry_date?: string
  text?: string
  score?: number
  snippet?: string | null
  matching_chunks?: Array<{
    text: string
    score: number
    chunk_index: number | null
    char_start: number | null
    char_end: number | null
  }>
}

function fakeItem(o: ItemOpts = {}) {
  return {
    entry_id: o.entry_id ?? 1,
    entry_date: o.entry_date ?? '2026-03-22',
    text: o.text ?? 'Vienna trip',
    score: o.score ?? 0.9,
    snippet: o.snippet ?? null,
    matching_chunks: o.matching_chunks ?? [],
  }
}

function fakeResponse(items: ReturnType<typeof fakeItem>[]) {
  return {
    query: 'vienna',
    reranker: 'AnthropicReranker',
    limit: 20,
    offset: 0,
    sort: 'relevance' as const,
    items,
  }
}

describe('SearchView', () => {
  enableAutoUnmount(beforeEach)

  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    // Default: auto-answer (fired after every search) resolves to "not a
    // question" so unrelated result-assertion tests aren't disturbed.
    mockAnswer.mockResolvedValue({
      question: '',
      answer: '',
      answered: false,
      is_question: false,
      citations: [],
      model: '',
    })
  })

  it('mounts and shows the initial state before any search', () => {
    const wrapper = mountView()
    expect(wrapper.find('[data-testid="search-view"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="initial-state"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="search-results"]').exists()).toBe(false)
  })

  it('does not render the retired mode toggle', () => {
    const wrapper = mountView()
    expect(wrapper.find('[data-testid="search-mode-keyword"]').exists()).toBe(
      false,
    )
    expect(wrapper.find('[data-testid="search-mode-semantic"]').exists()).toBe(
      false,
    )
  })

  it('renders the query input at 16px on mobile to avoid iOS focus zoom', () => {
    // iOS Safari force-zooms when a focused input's font-size is < 16px.
    // The query input must use the design system's responsive
    // `text-base sm:text-sm` (16px mobile, 14px desktop) and must NOT
    // hard-code a bare `text-sm` (14px everywhere), which triggers the zoom.
    const wrapper = mountView()
    const classes = wrapper.find('[data-testid="search-query-input"]').classes()
    expect(classes).toContain('text-base')
    expect(classes).toContain('sm:text-sm')
    expect(classes).not.toContain('text-sm')
  })

  it('submitting with an empty query does not fire a request', async () => {
    const wrapper = mountView()
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()
    expect(mockSearch).not.toHaveBeenCalled()
  })

  it('submitting a query calls the API without a mode parameter', async () => {
    mockSearch.mockResolvedValue(
      fakeResponse([
        fakeItem({
          entry_id: 1,
          entry_date: '2026-03-22',
          score: 1.0,
          snippet: 'today was \x02Vienna\x03 trip',
        }),
      ]),
    )

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    expect(mockSearch).toHaveBeenCalledTimes(1)
    const call = mockSearch.mock.calls[0][0]
    expect(call.q).toBe('vienna')
    // `mode` was retired — the request must not include it.
    expect(call).not.toHaveProperty('mode')

    const rows = wrapper.findAll('[data-testid="search-result-row"]')
    expect(rows).toHaveLength(1)
    expect(rows[0].text()).toContain('2026-03-22')
    expect(rows[0].text()).toContain('100%')
  })

  it('renders the empty state when the server returns zero items', async () => {
    mockSearch.mockResolvedValue(fakeResponse([]))

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('nothing')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    expect(wrapper.find('[data-testid="empty-state"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="search-results"]').exists()).toBe(false)
  })

  it('renders the server error in an error banner', async () => {
    const { ApiRequestError } = await import('@/api/client')
    mockSearch.mockRejectedValueOnce(
      new ApiRequestError(400, 'invalid_query', 'Query could not be parsed'),
    )

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('"')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const banner = wrapper.find('[data-testid="error-banner"]')
    expect(banner.exists()).toBe(true)
    expect(banner.text()).toContain('Query could not be parsed')
  })

  it('applies a date range filter when submitting', async () => {
    mockSearch.mockResolvedValue(fakeResponse([]))

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper
      .find('[data-testid="search-start-date"]')
      .setValue('2026-03-01')
    await wrapper.find('[data-testid="search-end-date"]').setValue('2026-03-31')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const call = mockSearch.mock.calls[0][0]
    expect(call.start_date).toBe('2026-03-01')
    expect(call.end_date).toBe('2026-03-31')
  })

  it('result link includes ?chunk=N when the dense retriever found a chunk', async () => {
    mockSearch.mockResolvedValue(
      fakeResponse([
        fakeItem({
          entry_id: 42,
          matching_chunks: [
            {
              text: 'Vienna',
              score: 0.9,
              chunk_index: 3,
              char_start: 10,
              char_end: 16,
            },
          ],
        }),
      ]),
    )

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const href = wrapper
      .find('[data-testid="search-result-link"]')
      .attributes('href') as string
    expect(href).toContain('/entries/42')
    expect(href).toContain('chunk=3')
  })

  it('result link omits ?chunk= when only BM25 hit (no per-chunk match)', async () => {
    mockSearch.mockResolvedValue(
      fakeResponse([
        fakeItem({
          entry_id: 7,
          score: 1.0,
          snippet: '\x02Vienna\x03',
          matching_chunks: [],
        }),
      ]),
    )

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const href = wrapper
      .find('[data-testid="search-result-link"]')
      .attributes('href') as string
    expect(href).toContain('/entries/7')
    expect(href).not.toContain('chunk=')
  })

  it('renders "Matched by keywords" when only BM25 contributed', async () => {
    mockSearch.mockResolvedValue(
      fakeResponse([
        fakeItem({
          score: 1.0,
          snippet: '\x02Vienna\x03 trip',
          matching_chunks: [],
        }),
      ]),
    )

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const explanation = wrapper.find('[data-testid="match-explanation"]')
    expect(explanation.exists()).toBe(true)
    expect(explanation.text()).toContain('Matched by keywords')
  })

  it('renders "Matched by meaning" when only dense contributed', async () => {
    mockSearch.mockResolvedValue(
      fakeResponse([
        fakeItem({
          entry_id: 10,
          score: 0.82,
          snippet: null,
          matching_chunks: [
            {
              text: 'Trip to Vienna',
              score: 0.82,
              chunk_index: 0,
              char_start: 0,
              char_end: 14,
            },
          ],
        }),
      ]),
    )

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('travel')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const explanation = wrapper.find('[data-testid="match-explanation"]')
    expect(explanation.exists()).toBe(true)
    expect(explanation.text()).toContain('Matched by meaning')
    expect(explanation.text()).toContain('82%')
  })

  it('renders combined "keywords and meaning" when both signals are present', async () => {
    mockSearch.mockResolvedValue(
      fakeResponse([
        fakeItem({
          score: 0.95,
          snippet: '\x02Vienna\x03 trip',
          matching_chunks: [
            {
              text: 'Vienna trip yesterday',
              score: 0.88,
              chunk_index: 0,
              char_start: 0,
              char_end: 21,
            },
          ],
        }),
      ]),
    )

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const explanation = wrapper.find('[data-testid="match-explanation"]')
    expect(explanation.exists()).toBe(true)
    expect(explanation.text()).toContain('keywords and meaning')
  })

  it('"All time" preset is the default and backfills 2026-01-01 → today', async () => {
    const wrapper = mountView()
    await wrapper.vm.$nextTick()
    const select = wrapper.find('[data-testid="search-range-preset"]')
      .element as HTMLSelectElement
    expect(select.value).toBe('all')
    const start = wrapper.find('[data-testid="search-start-date"]')
      .element as HTMLInputElement
    const end = wrapper.find('[data-testid="search-end-date"]')
      .element as HTMLInputElement
    expect(start.value).toBe('2026-01-01')
    expect(end.value).not.toBe('')
  })

  it('selecting "All time" after another preset re-populates 2026-01-01 → today', async () => {
    const wrapper = mountView()
    await wrapper
      .find('[data-testid="search-range-preset"]')
      .setValue('last_1_month')
    await wrapper.find('[data-testid="search-range-preset"]').setValue('all')

    const start = wrapper.find('[data-testid="search-start-date"]')
      .element as HTMLInputElement
    const end = wrapper.find('[data-testid="search-end-date"]')
      .element as HTMLInputElement
    expect(start.value).toBe('2026-01-01')
    expect(end.value).not.toBe('')
  })

  it('omits date params from the request when the "All time" preset is active', async () => {
    mockSearch.mockResolvedValue(fakeResponse([]))

    const wrapper = mountView()
    await wrapper.vm.$nextTick()
    // The visual backfill still populates the inputs…
    const start = wrapper.find('[data-testid="search-start-date"]')
      .element as HTMLInputElement
    expect(start.value).toBe('2026-01-01')

    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    // …but "All time" means unconstrained, so no dates go on the wire.
    const call = mockSearch.mock.calls[0][0]
    expect(call).not.toHaveProperty('start_date')
    expect(call).not.toHaveProperty('end_date')
  })

  it('re-selecting "All time" after a narrower preset drops the date params again', async () => {
    mockSearch.mockResolvedValue(fakeResponse([]))

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper
      .find('[data-testid="search-range-preset"]')
      .setValue('last_1_month')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()
    expect(mockSearch.mock.calls[0][0]).toHaveProperty('start_date')

    mockSearch.mockClear()
    await wrapper.find('[data-testid="search-range-preset"]').setValue('all')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const call = mockSearch.mock.calls[0][0]
    expect(call).not.toHaveProperty('start_date')
    expect(call).not.toHaveProperty('end_date')
  })

  it('sort auto-resubmit under "All time" also omits date params', async () => {
    mockSearch.mockResolvedValue(fakeResponse([]))

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    mockSearch.mockClear()
    await wrapper.find('[data-testid="search-sort"]').setValue('date_desc')
    await flushPromises()

    expect(mockSearch).toHaveBeenCalledTimes(1)
    const call = mockSearch.mock.calls[0][0]
    expect(call).toMatchObject({ sort: 'date_desc' })
    expect(call).not.toHaveProperty('start_date')
    expect(call).not.toHaveProperty('end_date')
  })

  it('selecting a preset populates the date inputs', async () => {
    mockSearch.mockResolvedValue(fakeResponse([]))

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper
      .find('[data-testid="search-range-preset"]')
      .setValue('last_1_month')
    // Picking a preset should fill From/To.
    const start = wrapper.find('[data-testid="search-start-date"]')
      .element as HTMLInputElement
    const end = wrapper.find('[data-testid="search-end-date"]')
      .element as HTMLInputElement
    expect(start.value).not.toBe('')
    expect(end.value).not.toBe('')

    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const call = mockSearch.mock.calls[0][0]
    expect(call.start_date).toBe(start.value)
    expect(call.end_date).toBe(end.value)
  })

  it('editing a date input flips the preset to "custom"', async () => {
    const wrapper = mountView()
    await wrapper
      .find('[data-testid="search-range-preset"]')
      .setValue('last_3_months')
    expect(
      (
        wrapper.find('[data-testid="search-range-preset"]')
          .element as HTMLSelectElement
      ).value,
    ).toBe('last_3_months')

    await wrapper
      .find('[data-testid="search-start-date"]')
      .setValue('2026-01-01')

    expect(
      (
        wrapper.find('[data-testid="search-range-preset"]')
          .element as HTMLSelectElement
      ).value,
    ).toBe('custom')
  })

  it('submits the chosen sort to the API', async () => {
    mockSearch.mockResolvedValue(fakeResponse([]))

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-sort"]').setValue('date_desc')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    expect(mockSearch.mock.calls[0][0]).toMatchObject({ sort: 'date_desc' })
  })

  it('changing sort after a search auto-resubmits with the new sort', async () => {
    mockSearch.mockResolvedValue(fakeResponse([]))

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()
    expect(mockSearch).toHaveBeenCalledTimes(1)

    mockSearch.mockClear()
    await wrapper.find('[data-testid="search-sort"]').setValue('date_desc')
    await flushPromises()

    expect(mockSearch).toHaveBeenCalledTimes(1)
    expect(mockSearch.mock.calls[0][0]).toMatchObject({
      sort: 'date_desc',
      q: 'vienna',
      offset: 0,
    })
  })

  it('changing sort before any search does not fire a request', async () => {
    const wrapper = mountView()
    await wrapper.find('[data-testid="search-sort"]').setValue('date_desc')
    await flushPromises()
    expect(mockSearch).not.toHaveBeenCalled()
  })

  it('omits sort from the request when "Relevance" is selected', async () => {
    mockSearch.mockResolvedValue(fakeResponse([]))

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const call = mockSearch.mock.calls[0][0]
    expect(call).not.toHaveProperty('sort')
  })

  it('shows a spinner inside the Search button while loading', async () => {
    // Hold the request open so we can assert the loading state.
    let resolve!: (v: ReturnType<typeof fakeResponse>) => void
    mockSearch.mockReturnValueOnce(
      new Promise((r) => {
        resolve = r
      }),
    )

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    expect(wrapper.find('[data-testid="search-submit-spinner"]').exists()).toBe(
      true,
    )
    expect(
      (
        wrapper.find('[data-testid="search-submit"]')
          .element as HTMLButtonElement
      ).disabled,
    ).toBe(true)
    expect(wrapper.find('[data-testid="search-submit"]').text()).toContain(
      'Searching',
    )

    resolve(fakeResponse([]))
    await flushPromises()

    expect(wrapper.find('[data-testid="search-submit-spinner"]').exists()).toBe(
      false,
    )
    expect(wrapper.find('[data-testid="search-submit"]').text()).toBe('Search')
  })

  it('shows the centred loading state while the first search is in flight', async () => {
    let resolve!: (v: ReturnType<typeof fakeResponse>) => void
    mockSearch.mockReturnValueOnce(
      new Promise((r) => {
        resolve = r
      }),
    )

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const loading = wrapper.find('[data-testid="loading-state"]')
    expect(loading.exists()).toBe(true)
    // Spinner svg lives inside the loading state block.
    expect(loading.find('svg').exists()).toBe(true)
    expect(loading.text()).toContain('Searching')

    resolve(fakeResponse([]))
    await flushPromises()

    expect(wrapper.find('[data-testid="loading-state"]').exists()).toBe(false)
  })

  it('renders no standalone answer button or manual prompt', () => {
    const wrapper = mountView()
    expect(wrapper.find('[data-testid="search-answer"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="answer-prompt"]').exists()).toBe(false)
  })

  it('auto-calls runAnswer after a successful search', async () => {
    const { useSearchStore } = await import('@/stores/search')
    mockSearch.mockResolvedValue(fakeResponse([fakeItem({ snippet: 'back' })]))
    const wrapper = mountView()
    const store = useSearchStore()
    const spy = vi.spyOn(store, 'runAnswer').mockResolvedValue()

    await wrapper
      .find('[data-testid="search-query-input"]')
      .setValue('when did my back start hurting?')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    expect(spy).toHaveBeenCalledTimes(1)
  })

  it('does not auto-answer when the search itself errors', async () => {
    const { useSearchStore } = await import('@/stores/search')
    const { ApiRequestError } = await import('@/api/client')
    mockSearch.mockRejectedValueOnce(
      new ApiRequestError(400, 'invalid_query', 'bad'),
    )
    const wrapper = mountView()
    const store = useSearchStore()
    const spy = vi.spyOn(store, 'runAnswer').mockResolvedValue()

    await wrapper.find('[data-testid="search-query-input"]').setValue('boom')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    expect(spy).not.toHaveBeenCalled()
  })

  it('renders the answer in a visually distinct tile with citations', async () => {
    const { useSearchStore } = await import('@/stores/search')
    const wrapper = mountView()
    const store = useSearchStore()
    store.answer = 'Your back pain began on 2026-02-14.'
    store.answered = true
    store.answerCitations = [
      { entry_id: 42, entry_date: '2026-02-14', snippet: 'lower back' },
    ]
    await flushPromises()

    const panel = wrapper.find('[data-testid="answer-panel"]')
    expect(panel.exists()).toBe(true)
    // Distinct from result cards: thicker accent border + "Answer" header.
    expect(panel.classes()).toContain('border-2')
    expect(panel.text()).toContain('Answer')
    expect(panel.text()).toContain('2026-02-14')
    expect(
      wrapper.find('[data-testid="answer-citation"]').attributes('href'),
    ).toContain('/entries/42')
  })

  it('shows Thinking… while answering a question but not a keyword search', async () => {
    const { useSearchStore } = await import('@/stores/search')
    const wrapper = mountView()
    const store = useSearchStore()

    // Keyword query loading → no tile (avoids a flash on non-questions).
    store.hasRun = true
    store.lastRunQuery = 'vienna atlas'
    store.answerLoading = true
    await flushPromises()
    expect(wrapper.find('[data-testid="answer-panel"]').exists()).toBe(false)

    // Question query loading → Thinking… tile.
    store.lastRunQuery = 'when did my back start hurting?'
    await flushPromises()
    const panel = wrapper.find('[data-testid="answer-panel"]')
    expect(panel.exists()).toBe(true)
    expect(panel.text()).toContain('Thinking…')
  })

  it('renders the answer error in the tile', async () => {
    const { useSearchStore } = await import('@/stores/search')
    const wrapper = mountView()
    const store = useSearchStore()
    store.answerError = 'Answer unavailable — see the results below.'
    await flushPromises()
    expect(wrapper.find('[data-testid="answer-error"]').text()).toContain(
      'Answer unavailable',
    )
  })

  it('answer tile no longer shows the ✨ star', async () => {
    mockSearch.mockResolvedValue({
      query: 'when',
      reranker: 'r',
      limit: 20,
      offset: 0,
      sort: 'relevance' as const,
      items: [],
    })
    mockAnswer.mockResolvedValue({
      question: 'when?',
      answer: 'On 2026-02-14.',
      answered: true,
      is_question: true,
      citations: [{ entry_id: 42, entry_date: '2026-02-14', snippet: 'back' }],
      model: 'm',
    })
    const wrapper = mountView()
    await wrapper
      .find('[data-testid="search-query-input"]')
      .setValue('when did my back hurt?')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()
    const panel = wrapper.find('[data-testid="answer-panel"]')
    expect(panel.exists()).toBe(true)
    expect(panel.text()).not.toContain('✨')
    expect(panel.text()).toContain('Answer')
  })

  it('"Continue this conversation" starts a conversation and navigates', async () => {
    mockSearch.mockResolvedValue({
      query: 'when did my back hurt?',
      reranker: 'r',
      limit: 20,
      offset: 0,
      sort: 'relevance' as const,
      items: [],
    })
    mockAnswer.mockResolvedValue({
      question: 'when?',
      answer: 'On 2026-02-14.',
      answered: true,
      is_question: true,
      citations: [{ entry_id: 42, entry_date: '2026-02-14', snippet: 'back' }],
      model: 'm',
    })
    const wrapper = mountView()
    await wrapper
      .find('[data-testid="search-query-input"]')
      .setValue('when did my back hurt?')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const { useConversationsStore } = await import('@/stores/conversations')
    const convStore = useConversationsStore()
    const startSpy = vi.spyOn(convStore, 'start').mockResolvedValue(7)
    const pushSpy = vi.spyOn(router, 'push')

    await wrapper.find('[data-testid="continue-conversation"]').trigger('click')
    await flushPromises()

    expect(startSpy).toHaveBeenCalledWith({
      question: 'when did my back hurt?',
      answer: 'On 2026-02-14.',
      citations: [{ entry_id: 42, entry_date: '2026-02-14', snippet: 'back' }],
    })
    expect(pushSpy).toHaveBeenCalledWith('/conversations/7')
  })

  it('"Continue this conversation" surfaces an error and does not navigate on failure', async () => {
    mockSearch.mockResolvedValue({
      query: 'when did my back hurt?',
      reranker: 'r',
      limit: 20,
      offset: 0,
      sort: 'relevance' as const,
      items: [],
    })
    mockAnswer.mockResolvedValue({
      question: 'when?',
      answer: 'On 2026-02-14.',
      answered: true,
      is_question: true,
      citations: [{ entry_id: 42, entry_date: '2026-02-14', snippet: 'back' }],
      model: 'm',
    })
    const wrapper = mountView()
    await wrapper
      .find('[data-testid="search-query-input"]')
      .setValue('when did my back hurt?')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    const { useConversationsStore } = await import('@/stores/conversations')
    const convStore = useConversationsStore()
    vi.spyOn(convStore, 'start').mockRejectedValue(new Error('boom'))
    const pushSpy = vi.spyOn(router, 'push')

    await wrapper.find('[data-testid="continue-conversation"]').trigger('click')
    await flushPromises()

    expect(pushSpy).not.toHaveBeenCalled()
    expect(
      wrapper.find('[data-testid="continue-conversation-error"]').exists(),
    ).toBe(true)
  })

  it('Next button fires a new search with the advanced offset', async () => {
    const twentyItems = Array.from({ length: 20 }, (_, i) =>
      fakeItem({
        entry_id: i + 1,
        entry_date: `2026-03-${String(i + 1).padStart(2, '0')}`,
        text: `Entry ${i + 1}`,
        score: 0.5,
        matching_chunks: [
          {
            text: `Entry ${i + 1}`,
            score: 0.5,
            chunk_index: 0,
            char_start: 0,
            char_end: 10,
          },
        ],
      }),
    )
    mockSearch.mockResolvedValue(fakeResponse(twentyItems))

    const wrapper = mountView()
    await wrapper.find('[data-testid="search-query-input"]').setValue('e')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    mockSearch.mockClear()
    await wrapper.find('[data-testid="search-next-page"]').trigger('click')
    await flushPromises()

    const call = mockSearch.mock.calls[0][0]
    expect(call.offset).toBe(20)
  })
})

describe('SearchView in a demo account', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('searches but never asks for an answer, and says why', async () => {
    mockSearch.mockResolvedValue({
      ...fakeResponse([fakeItem({ snippet: 'back' })]),
      query: 'when did my back start hurting?',
    })
    const wrapper = mountView(demoPinia())

    await wrapper
      .find('[data-testid="search-query-input"]')
      .setValue('when did my back start hurting?')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    expect(mockSearch).toHaveBeenCalled()
    expect(mockAnswer).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="answer-locked"]').text()).toContain(
      'locked in the demo account',
    )
    expect(wrapper.find('[data-testid="answer-panel"]').exists()).toBe(false)
  })

  it('shows no lock line for a keyword search', async () => {
    mockSearch.mockResolvedValue(fakeResponse([]))
    const wrapper = mountView(demoPinia())

    await wrapper.find('[data-testid="search-query-input"]').setValue('vienna')
    await wrapper.find('[data-testid="search-form"]').trigger('submit')
    await flushPromises()

    expect(wrapper.find('[data-testid="answer-locked"]').exists()).toBe(false)
  })
})
