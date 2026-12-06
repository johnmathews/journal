<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useElementSize } from '@vueuse/core'
import type { CalendarDay } from '@/types/dashboard'
import {
  HEATMAP_DAY_LABEL_WIDTH,
  daysBetween,
  heatmapCellSize,
} from '@/utils/heatmapLayout'

/**
 * Calendar heatmap tile body. Pure CSS-grid rendering — no Chart.js
 * instance to own. The window it draws (and the fetch keyed on it)
 * comes from `DashboardView.vue` via utils/heatmapLayout; the cell size
 * is worked out here from the heatmap's own width. A window wider than
 * the tile shrinks the cells to a 10px floor, then scrolls, opening at
 * the newest week (mockups/261206-heatmap-range, option B).
 */
interface Props {
  days: CalendarDay[]
  loading: boolean
  hasLoaded: boolean
  error: string | null
  /** The window the grid should span (already width-expanded by the view). */
  dateRange: { from: string | null; to: string | null }
  /** The "All time" range: the subtitle names the first entry's month. */
  allTime?: boolean
}

const props = withDefaults(defineProps<Props>(), { allTime: false })

const MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
]

/** What the subtitle says the grid covers, e.g. "over the last 12 months". */
const spanLabel = computed<string>(() => {
  if (props.allTime) {
    const first = props.days.reduce<string | null>(
      (min, d) => (min === null || d.date < min ? d.date : min),
      null,
    )
    if (!first) return ''
    const [y, m] = first.split('-').map(Number)
    return `since ${MONTH_NAMES[m - 1]} ${y}`
  }
  const { from, to } = props.dateRange
  if (!from || !to) return ''
  const days = daysBetween(from, to)
  if (days >= 365 * 2) {
    const y = Math.round(days / 365)
    return `over the last ${y} years`
  }
  if (days >= 60) {
    const m = Math.round(days / 30.44)
    return `over the last ${m} months`
  }
  const w = Math.max(1, Math.round(days / 7))
  return w === 1 ? 'over the last week' : `over the last ${w} weeks`
})

interface HeatmapCell {
  date: string
  entry_count: number
  total_words: number
}

interface HeatmapMonth {
  label: string
  colStart: number
}

function localIso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/**
 * One column per week, Monday first; `null` marks a day after the end
 * of the window. Built once per change, so rendering is linear in days.
 */
const calendarGrid = computed(() => {
  const days = props.days
  if (days.length === 0)
    return {
      columns: [] as (HeatmapCell | null)[][],
      cells: [] as HeatmapCell[],
      weeks: 0,
      months: [] as HeatmapMonth[],
    }

  const lookup = new Map<string, CalendarDay>()
  for (const d of days) lookup.set(d.date, d)

  const sortedDates = days.map((d) => d.date).sort()
  const { from: heatFrom, to: heatTo } = props.dateRange
  const startDate = new Date((heatFrom ?? sortedDates[0]) + 'T00:00:00')
  const endIso = heatTo ?? sortedDates[sortedDates.length - 1]

  // Align start to the Monday of its week
  const startDay = startDate.getDay() // 0=Sun, 1=Mon, ...
  startDate.setDate(startDate.getDate() - (startDay === 0 ? 6 : startDay - 1))

  const columns: (HeatmapCell | null)[][] = []
  const cells: HeatmapCell[] = []
  const months: HeatmapMonth[] = []
  let lastMonth = -1
  const cur = new Date(startDate)
  while (localIso(cur) <= endIso) {
    const column: (HeatmapCell | null)[] = []
    for (let dow = 0; dow < 7; dow++) {
      const iso = localIso(cur)
      if (iso > endIso) {
        column.push(null)
      } else {
        if (cur.getMonth() !== lastMonth) {
          months.push({
            label: cur.toLocaleDateString('en-US', { month: 'short' }),
            colStart: columns.length,
          })
          lastMonth = cur.getMonth()
        }
        const data = lookup.get(iso)
        const cell = {
          date: iso,
          entry_count: data?.entry_count ?? 0,
          total_words: data?.total_words ?? 0,
        }
        column.push(cell)
        cells.push(cell)
      }
      cur.setDate(cur.getDate() + 1)
    }
    columns.push(column)
  }

  return { columns, cells, weeks: columns.length, months }
})

// --- Size and scroll ---

const contentEl = ref<HTMLElement | null>(null)
const scrollEl = ref<HTMLElement | null>(null)
const { width: contentWidth } = useElementSize(contentEl)

const cellSize = computed(() =>
  heatmapCellSize(contentWidth.value, calendarGrid.value.weeks),
)
const columnWidth = computed(() => cellSize.value.cell + cellSize.value.gap)
const gridWidth = computed(() =>
  Math.max(
    0,
    calendarGrid.value.weeks * columnWidth.value - cellSize.value.gap,
  ),
)
const cellStyle = computed(() => ({
  width: `${cellSize.value.cell}px`,
  height: `${cellSize.value.cell}px`,
}))

/** Month labels need about 26px; drop one that would crowd the one before. */
const MONTH_LABEL_SPACE = 26
const monthLabels = computed(() => {
  const out: { label: string; left: number }[] = []
  let lastLeft = -Infinity
  for (const m of calendarGrid.value.months) {
    const left = m.colStart * columnWidth.value
    if (left - lastLeft < MONTH_LABEL_SPACE) continue
    out.push({ label: m.label, left })
    lastLeft = left
  }
  return out
})

/** True once the grid is scrolled away from its oldest week: fade that edge. */
const moreToTheLeft = ref(false)
function onScroll(): void {
  moreToTheLeft.value = (scrollEl.value?.scrollLeft ?? 0) > 2
}

// Open at the newest week whenever the grid or its cell size changes.
watch(
  [calendarGrid, cellSize, scrollEl],
  async () => {
    await nextTick()
    const el = scrollEl.value
    if (!el) return
    el.scrollLeft = el.scrollWidth
    onScroll()
  },
  { flush: 'post', immediate: true },
)

// Quantile thresholds for word-count heatmap coloring.
// Uses 25th/50th/75th percentiles of non-zero days so that
// outlier heavy-writing days stand out clearly.
const heatmapThresholds = computed(() => {
  const wordCounts = calendarGrid.value.cells
    .map((c) => c.total_words)
    .filter((w) => w > 0)
    .sort((a, b) => a - b)
  if (wordCounts.length === 0) return { p25: 1, p50: 2, p75: 3 }
  const pct = (p: number) =>
    wordCounts[
      Math.min(Math.floor(p * wordCounts.length), wordCounts.length - 1)
    ]
  return { p25: pct(0.25), p50: pct(0.5), p75: pct(0.75) }
})

/** A day with no words. */
const EMPTY_COLOUR = 'bg-gray-100 dark:bg-gray-700'

/** One colour per quantile bucket, fewest words first. The legend draws these same classes. */
const BUCKET_COLOURS = [
  'bg-accent-heat-low dark:bg-accent-300/40', // ≤ p25 (the 200; graphite's 300, accents.css)
  'bg-accent-400 dark:bg-accent-400/60', // ≤ p50
  'bg-accent-500 dark:bg-accent-500/70', // ≤ p75
  'bg-accent-700 dark:bg-accent-400', // above p75
] as const

function heatmapColor(words: number): string {
  if (words === 0) return EMPTY_COLOUR
  const { p25, p50, p75 } = heatmapThresholds.value
  if (words <= p25) return BUCKET_COLOURS[0]
  if (words <= p50) return BUCKET_COLOURS[1]
  if (words <= p75) return BUCKET_COLOURS[2]
  return BUCKET_COLOURS[3]
}

function heatmapTooltip(cell: HeatmapCell): string {
  const d = new Date(cell.date + 'T00:00:00')
  const formatted = d.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })
  return `${formatted}: ${cell.total_words.toLocaleString()} words (${cell.entry_count} ${cell.entry_count === 1 ? 'entry' : 'entries'})`
}

const WEEKDAY_LABELS = ['Mon', '', 'Wed', '', 'Fri', '', 'Sun']
</script>

<template>
  <header class="mb-3 flex items-start justify-between gap-2">
    <div>
      <h2 class="text-sm font-semibold text-gray-800 dark:text-gray-100">
        Writing Consistency
      </h2>
      <p class="text-xs text-gray-600 dark:text-gray-300">
        Daily word count{{ spanLabel ? ` ${spanLabel}` : '' }}.
      </p>
    </div>
  </header>

  <div
    v-if="loading && !hasLoaded"
    class="py-12 text-center text-gray-600 dark:text-gray-300 text-sm"
    data-testid="dashboard-calendar-loading"
  >
    Loading calendar data…
  </div>

  <div
    v-else-if="error"
    class="mb-3 bg-red-50 dark:bg-red-900/20 text-error-ink border border-red-200 dark:border-red-800/40 rounded-lg px-3 py-2 text-sm"
    data-testid="dashboard-calendar-error"
  >
    {{ error }}
  </div>

  <div
    v-else-if="days.length === 0"
    class="py-8 text-center text-gray-600 dark:text-gray-300 text-sm"
    data-testid="dashboard-calendar-empty"
  >
    No calendar data available for this range.
  </div>

  <div v-else ref="contentEl" data-testid="dashboard-calendar-content">
    <div class="flex">
      <!-- Day-of-week labels, pinned while the weeks scroll -->
      <div
        class="flex flex-none flex-col pr-1.5 text-[11px] text-gray-600 dark:text-gray-300"
        :style="{
          width: `${HEATMAP_DAY_LABEL_WIDTH}px`,
          marginTop: '20px',
          gap: `${cellSize.gap}px`,
        }"
      >
        <div
          v-for="(lbl, li) in WEEKDAY_LABELS"
          :key="li"
          class="flex items-center justify-end leading-none"
          :style="{ height: `${cellSize.cell}px` }"
        >
          {{ lbl }}
        </div>
      </div>

      <div
        ref="scrollEl"
        class="min-w-0 flex-1 overflow-x-auto pb-1.5"
        :class="{
          '[mask-image:linear-gradient(to_right,transparent,black_28px)]':
            moreToTheLeft,
        }"
        role="region"
        aria-label="Daily word count by week"
        tabindex="0"
        data-testid="dashboard-calendar-scroll"
        @scroll.passive="onScroll"
      >
        <div class="relative" :style="{ width: `${gridWidth}px` }">
          <!-- Month labels -->
          <div
            class="relative mb-1 h-4 text-[11px] text-gray-600 dark:text-gray-300"
          >
            <div
              v-for="m in monthLabels"
              :key="m.left"
              class="absolute top-0 whitespace-nowrap"
              :style="{ left: `${m.left}px` }"
            >
              {{ m.label }}
            </div>
          </div>

          <!-- Week columns -->
          <div
            class="flex"
            :style="{ gap: `${cellSize.gap}px` }"
            :data-cell-size="cellSize.cell"
            :data-cell-gap="cellSize.gap"
            data-testid="dashboard-calendar-grid"
          >
            <div
              v-for="(week, wi) in calendarGrid.columns"
              :key="wi"
              class="flex flex-col"
              :style="{ gap: `${cellSize.gap}px` }"
              data-testid="dashboard-calendar-week"
            >
              <template v-for="(c, di) in week" :key="di">
                <div
                  v-if="c"
                  class="rounded-sm"
                  :class="heatmapColor(c.total_words)"
                  :style="cellStyle"
                  :title="heatmapTooltip(c)"
                  :data-testid="`dashboard-calendar-cell-${c.date}`"
                ></div>
                <div v-else :style="cellStyle"></div>
              </template>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Legend -->
    <div
      class="flex items-center gap-2 mt-3 text-[11px] text-gray-600 dark:text-gray-300"
      data-testid="dashboard-calendar-legend"
    >
      <span>Fewer words</span>
      <div
        v-for="colour in [EMPTY_COLOUR, ...BUCKET_COLOURS]"
        :key="colour"
        class="w-[18px] h-[18px] rounded-sm"
        :class="colour"
      ></div>
      <span>More words</span>
    </div>
  </div>
</template>
