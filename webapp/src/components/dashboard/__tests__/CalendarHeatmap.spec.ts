import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises, enableAutoUnmount } from '@vue/test-utils'
import { defineComponent } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import CalendarHeatmap from '../CalendarHeatmap.vue'
import { useDashboardStore } from '@/stores/dashboard'

vi.mock('@/api/dashboard', () => ({
  fetchCalendarHeatmap: vi.fn().mockResolvedValue({
    from: '2026-01-11',
    to: '2026-04-11',
    days: [],
  }),
}))

// The heatmap measures its own width (useElementSize). happy-dom has no
// layout, so a test that needs a real tile width sets it here before
// mounting; NaN (the default) is what happy-dom reports.
const size = vi.hoisted(() => ({ width: Number.NaN }))
vi.mock('@vueuse/core', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@vueuse/core')>()
  const { ref } = await import('vue')
  return {
    ...actual,
    useElementSize: () => ({
      width: ref(size.width),
      height: ref(0),
      stop: () => {},
    }),
  }
})

import { fetchCalendarHeatmap } from '@/api/dashboard'
const mockCalendar = vi.mocked(fetchCalendarHeatmap)

// The view computes the visible window from the measured tile width
// (zero under happy-dom → rolling last_3_months fallback). The harness
// pins the same window explicitly so the grid matches what the view
// would render with the clock pinned below.
const DATE_RANGE = { from: '2025-12-15', to: '2026-03-15' }

const Harness = defineComponent({
  components: { CalendarHeatmap },
  setup() {
    const store = useDashboardStore()
    return { store, dateRange: DATE_RANGE }
  },
  template: `
    <CalendarHeatmap
      :days="store.calendarDays"
      :loading="store.calendarLoading"
      :has-loaded="store.calendarHasLoaded"
      :error="store.calendarError"
      :date-range="dateRange"
    />`,
})

async function mountWithCalendar() {
  const store = useDashboardStore()
  await store.loadCalendarHeatmap({ from: DATE_RANGE.from, to: DATE_RANGE.to })
  const wrapper = mount(Harness)
  await flushPromises()
  return wrapper
}

describe('CalendarHeatmap', () => {
  enableAutoUnmount(beforeEach)

  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    // The heatmap grid window is derived from `new Date()` in the view
    // (rolling last_3_months fallback under happy-dom's zero element
    // width), so the March-2026 fixture dates below age out of the grid
    // on a real clock. Pin Date only — faking timers would break
    // flushPromises().
    vi.useFakeTimers({ now: new Date('2026-03-15T12:00:00'), toFake: ['Date'] })
  })

  afterEach(() => {
    vi.useRealTimers()
    size.width = Number.NaN
  })

  it('renders the grid and legend when data is present', async () => {
    mockCalendar.mockResolvedValue({
      from: '2026-01-11',
      to: '2026-04-11',
      days: [
        { date: '2026-03-02', entry_count: 2, total_words: 400 },
        { date: '2026-03-09', entry_count: 1, total_words: 150 },
      ],
    })
    const wrapper = await mountWithCalendar()
    expect(
      wrapper.find('[data-testid="dashboard-calendar-content"]').exists(),
    ).toBe(true)
    expect(
      wrapper.find('[data-testid="dashboard-calendar-legend"]').exists(),
    ).toBe(true)
  })

  it('shows empty state when calendar has no data', async () => {
    mockCalendar.mockResolvedValue({
      from: '2026-01-11',
      to: '2026-04-11',
      days: [],
    })
    const wrapper = await mountWithCalendar()
    expect(
      wrapper.find('[data-testid="dashboard-calendar-empty"]').exists(),
    ).toBe(true)
  })

  it('shows error state when calendar fails', async () => {
    mockCalendar.mockRejectedValue(new Error('calendar fail'))
    const wrapper = await mountWithCalendar()
    expect(
      wrapper.find('[data-testid="dashboard-calendar-error"]').exists(),
    ).toBe(true)
    expect(
      wrapper.find('[data-testid="dashboard-calendar-error"]').text(),
    ).toContain('calendar fail')
  })

  it('colors cells by word count using quantile thresholds', async () => {
    // Provide a spread of word counts so quantile buckets are exercised:
    // p25 ≈ 100, p50 ≈ 300, p75 ≈ 800
    mockCalendar.mockResolvedValue({
      from: '2026-03-02',
      to: '2026-03-09',
      days: [
        { date: '2026-03-02', entry_count: 1, total_words: 50 },
        { date: '2026-03-03', entry_count: 1, total_words: 100 },
        { date: '2026-03-04', entry_count: 1, total_words: 300 },
        { date: '2026-03-05', entry_count: 1, total_words: 800 },
        { date: '2026-03-06', entry_count: 1, total_words: 2000 },
        { date: '2026-03-07', entry_count: 0, total_words: 0 },
      ],
    })
    const wrapper = await mountWithCalendar()
    // Zero-word cell gets the gray bg class
    const zeroCell = wrapper.find(
      '[data-testid="dashboard-calendar-cell-2026-03-07"]',
    )
    expect(zeroCell.exists()).toBe(true)
    expect(zeroCell.classes()).toContain('bg-gray-100')
    // Non-zero cells exist and have accent color classes
    const lowCell = wrapper.find(
      '[data-testid="dashboard-calendar-cell-2026-03-02"]',
    )
    expect(lowCell.exists()).toBe(true)
    expect(
      lowCell.classes().some((c: string) => c.startsWith('bg-accent')),
    ).toBe(true)
    // High word-count cell (outlier)
    const highCell = wrapper.find(
      '[data-testid="dashboard-calendar-cell-2026-03-06"]',
    )
    expect(highCell.exists()).toBe(true)
    expect(
      highCell.classes().some((c: string) => c.startsWith('bg-accent')),
    ).toBe(true)
  })

  it('has one legend swatch per cell colour, in the same order, top bucket included', async () => {
    // Non-zero words 50/100/300/800/2000 → p25=100, p50=300, p75=800: one day per bucket.
    mockCalendar.mockResolvedValue({
      from: '2026-03-02',
      to: '2026-03-09',
      days: [
        { date: '2026-03-02', entry_count: 1, total_words: 50 },
        { date: '2026-03-03', entry_count: 1, total_words: 100 },
        { date: '2026-03-04', entry_count: 1, total_words: 300 },
        { date: '2026-03-05', entry_count: 1, total_words: 800 },
        { date: '2026-03-06', entry_count: 1, total_words: 2000 },
        { date: '2026-03-07', entry_count: 0, total_words: 0 },
      ],
    })
    const wrapper = await mountWithCalendar()
    const colours = (classes: string[]) =>
      classes.filter((c) => /^(dark:)?bg-/.test(c)).join(' ')
    const cellColours = [
      '2026-03-07', // empty
      '2026-03-02', // ≤ p25
      '2026-03-04', // ≤ p50
      '2026-03-05', // ≤ p75
      '2026-03-06', // top
    ].map((date) =>
      colours(
        wrapper
          .find(`[data-testid="dashboard-calendar-cell-${date}"]`)
          .classes(),
      ),
    )
    expect(new Set(cellColours).size).toBe(5)
    const legendColours = wrapper
      .findAll('[data-testid="dashboard-calendar-legend"] > div')
      .map((swatch) => colours(swatch.classes()))
    expect(legendColours).toEqual(cellColours)
  })

  it('shows word count in tooltip text', async () => {
    mockCalendar.mockResolvedValue({
      from: '2026-03-02',
      to: '2026-03-04',
      days: [{ date: '2026-03-02', entry_count: 1, total_words: 1234 }],
    })
    const wrapper = await mountWithCalendar()
    const cell = wrapper.find(
      '[data-testid="dashboard-calendar-cell-2026-03-02"]',
    )
    expect(cell.exists()).toBe(true)
    const title = cell.attributes('title') ?? ''
    expect(title).toContain('1,234 words')
    expect(title).toContain('1 entry')
  })

  describe('a range wider than the tile (mockups/261206-heatmap-range, B)', () => {
    // A half-width desktop tile: 684px of content holds 31 weeks of 18px
    // cells. Sun 6 Dec 2026 is "today" for every test here.
    const HALF_TILE = 684
    const DAY_LABELS = 32

    function mountRange(
      dateRange: { from: string | null; to: string | null },
      days: { date: string; entry_count: number; total_words: number }[],
      extra: { allTime?: boolean } = {},
    ) {
      return mount(CalendarHeatmap, {
        props: {
          days,
          loading: false,
          hasLoaded: true,
          error: null,
          dateRange,
          ...extra,
        },
      })
    }

    function weekly(from: string, to: string) {
      const out = []
      for (
        let d = new Date(from + 'T00:00:00');
        d <= new Date(to + 'T00:00:00');
        d.setDate(d.getDate() + 3)
      ) {
        const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
        out.push({ date: iso, entry_count: 1, total_words: 200 })
      }
      return out
    }

    beforeEach(() => {
      vi.setSystemTime(new Date('2026-12-06T12:00:00'))
    })

    it('fits a whole year into a half-width tile by shrinking the cells', async () => {
      size.width = HALF_TILE
      const wrapper = mountRange(
        { from: '2025-12-01', to: '2026-12-06' },
        weekly('2025-12-01', '2026-12-06'),
      )
      await flushPromises()
      const grid = wrapper.find('[data-testid="dashboard-calendar-grid"]')
      const weeks = wrapper.findAll('[data-testid="dashboard-calendar-week"]')
      const cell = Number(grid.attributes('data-cell-size'))
      const gap = Number(grid.attributes('data-cell-gap'))
      expect(weeks).toHaveLength(53)
      expect(cell).toBe(10)
      // Every week, the newest included, inside the tile: nothing clipped.
      expect(weeks.length * (cell + gap) - gap).toBeLessThanOrEqual(
        HALF_TILE - DAY_LABELS,
      )
      expect(
        wrapper
          .find('[data-testid="dashboard-calendar-cell-2026-12-06"]')
          .exists(),
      ).toBe(true)
      expect(wrapper.text()).toContain(
        'Daily word count over the last 12 months.',
      )
    })

    it('keeps 18px cells when the range fits', async () => {
      size.width = HALF_TILE
      const wrapper = mountRange(
        { from: '2026-05-11', to: '2026-12-06' },
        weekly('2026-05-11', '2026-12-06'),
      )
      await flushPromises()
      const grid = wrapper.find('[data-testid="dashboard-calendar-grid"]')
      expect(grid.attributes('data-cell-size')).toBe('18')
      expect(grid.attributes('data-cell-gap')).toBe('3')
    })

    it('stops at 10px cells and scrolls, opening at the newest week', async () => {
      size.width = HALF_TILE
      // happy-dom has no layout: give the scroller a width to scroll through.
      const scrollWidth = vi
        .spyOn(HTMLElement.prototype, 'scrollWidth', 'get')
        .mockReturnValue(1800)
      const wrapper = mountRange(
        { from: '2024-01-08', to: '2026-12-06' },
        weekly('2024-01-08', '2026-12-06'),
        { allTime: true },
      )
      await flushPromises()
      const grid = wrapper.find('[data-testid="dashboard-calendar-grid"]')
      expect(
        wrapper.findAll('[data-testid="dashboard-calendar-week"]'),
      ).toHaveLength(152)
      expect(grid.attributes('data-cell-size')).toBe('10')
      const scroller = wrapper.find('[data-testid="dashboard-calendar-scroll"]')
      expect(scroller.classes()).toContain('overflow-x-auto')
      expect((scroller.element as HTMLElement).scrollLeft).toBe(1800)
      scrollWidth.mockRestore()
    })

    it('names the first entry for "All time"', async () => {
      size.width = HALF_TILE
      const wrapper = mountRange(
        { from: '2025-12-29', to: '2026-12-06' },
        weekly('2026-01-01', '2026-12-06'),
        { allTime: true },
      )
      await flushPromises()
      expect(wrapper.text()).toContain('Daily word count since January 2026.')
    })
  })
})
