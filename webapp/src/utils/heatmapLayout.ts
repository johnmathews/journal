/**
 * Layout of the dashboard's Writing Consistency heatmap: which days it
 * fetches, where its first column starts and how big its cells are.
 *
 * Decided on mockups/261206-heatmap-range (option B): a range that needs
 * more weeks than the tile holds shrinks its cells from 18px down to a
 * 10px floor, and past the floor the grid scrolls, opening at the newest
 * week. A range shorter than the tile still fills it with earlier weeks
 * at 18px, as it always has.
 *
 * Dates are ISO `YYYY-MM-DD` strings, handled as UTC days so the
 * arithmetic never crosses a DST change.
 */
import { alignToPeriodStart } from '@/utils/bins'

/** Width of the day-of-week label column on the grid's left. */
export const HEATMAP_DAY_LABEL_WIDTH = 32
/** The cell size when everything fits, and the gap between cells. */
export const HEATMAP_MAX_CELL = 18
export const HEATMAP_MAX_GAP = 3
/** The smallest cell, and its gap; below this the grid scrolls. */
export const HEATMAP_MIN_CELL = 10
export const HEATMAP_MIN_GAP = 2

const DAY_MS = 24 * 60 * 60 * 1000

function mondayOf(iso: string): string {
  return alignToPeriodStart(iso, 'week')
}

function addDays(iso: string, days: number): string {
  const d = new Date(iso + 'T00:00:00Z')
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

/** `width > 0`, also false for the NaN happy-dom and unmounted boxes report. */
function measured(width: number): boolean {
  return width > 0
}

/** How many 18px week columns fit in `width` (at least one). */
export function weeksThatFit(width: number): number {
  return Math.max(
    1,
    Math.floor(
      (width - HEATMAP_DAY_LABEL_WIDTH + HEATMAP_MAX_GAP) /
        (HEATMAP_MAX_CELL + HEATMAP_MAX_GAP),
    ),
  )
}

/** Monday of the first column that fills `width` at 18px, ending on today's week. */
function fillStart(today: string, width: number): string {
  return addDays(mondayOf(today), -7 * (weeksThatFit(width) - 1))
}

function earlier(a: string, b: string): string {
  return a < b ? a : b
}

/**
 * The days to fetch. "All time" (`rangeFrom` null) fetches everything,
 * since its first column is the first entry's Monday. Any other range
 * fetches from its first column's Monday, so the days before the range
 * start in that week are not drawn as days without an entry.
 */
export function heatmapFetchWindow(
  rangeFrom: string | null,
  today: string,
  width: number,
): { from: string | null; to: string } {
  if (!rangeFrom) return { from: null, to: today }
  const start = mondayOf(rangeFrom)
  return {
    from: measured(width) ? earlier(start, fillStart(today, width)) : start,
    to: today,
  }
}

/**
 * The window the grid draws: the fetch window, with "All time" starting
 * on its first entry's Monday (or earlier, to fill the tile).
 */
export function heatmapGridWindow(
  rangeFrom: string | null,
  today: string,
  width: number,
  firstDay: string | null,
): { from: string; to: string } {
  const fetched = heatmapFetchWindow(rangeFrom, today, width)
  if (fetched.from) return { from: fetched.from, to: today }
  const start = mondayOf(firstDay ?? today)
  return {
    from: measured(width) ? earlier(start, fillStart(today, width)) : start,
    to: today,
  }
}

/**
 * Cell size and gap for `weeks` columns in a box `width` wide: as large
 * as fits, from 18px down to 10px. At 10px the grid may be wider than
 * the box, and the box scrolls. An unmeasured box gets 18px.
 */
export function heatmapCellSize(
  width: number,
  weeks: number,
): { cell: number; gap: number } {
  if (!measured(width) || weeks <= 0) {
    return { cell: HEATMAP_MAX_CELL, gap: HEATMAP_MAX_GAP }
  }
  // The grid is weeks * (cell + gap) - gap wide.
  const column = (width - HEATMAP_DAY_LABEL_WIDTH + HEATMAP_MAX_GAP) / weeks
  if (column >= HEATMAP_MAX_CELL + HEATMAP_MAX_GAP) {
    return { cell: HEATMAP_MAX_CELL, gap: HEATMAP_MAX_GAP }
  }
  const gap = column >= 15 ? HEATMAP_MAX_GAP : HEATMAP_MIN_GAP
  const cell = Math.floor((width - HEATMAP_DAY_LABEL_WIDTH + gap) / weeks - gap)
  return { cell: Math.max(HEATMAP_MIN_CELL, cell), gap }
}

/** Whole days from `from` to `to`. */
export function daysBetween(from: string, to: string): number {
  return Math.round(
    (new Date(to + 'T00:00:00Z').getTime() -
      new Date(from + 'T00:00:00Z').getTime()) /
      DAY_MS,
  )
}
