import { describe, it, expect } from 'vitest'
import {
  daysBetween,
  heatmapCellSize,
  heatmapFetchWindow,
  heatmapGridWindow,
  weeksThatFit,
} from '../heatmapLayout'

// Every date is passed in, so nothing here reads the clock. "Today" is
// Sun 6 Dec 2026; its week starts Mon 30 Nov.
const TODAY = '2026-12-06'
// A half-width desktop tile: 684px of content holds 31 weeks at 18px.
const HALF_TILE = 684

describe('weeksThatFit', () => {
  it('counts 18px columns after the day labels', () => {
    expect(weeksThatFit(HALF_TILE)).toBe(31)
    // 31 columns of 21px minus the last gap: 648px of the 652 available.
    expect(31 * 21 - 3).toBeLessThanOrEqual(HALF_TILE - 32)
    expect(32 * 21 - 3).toBeGreaterThan(HALF_TILE - 32)
  })

  it('never returns fewer than one week', () => {
    expect(weeksThatFit(10)).toBe(1)
  })
})

describe('heatmapFetchWindow', () => {
  it('fetches everything for "All time"', () => {
    expect(heatmapFetchWindow(null, TODAY, HALF_TILE)).toEqual({
      from: null,
      to: TODAY,
    })
  })

  it('fetches a year from the Monday of its first week, not the weeks that fit', () => {
    expect(heatmapFetchWindow('2025-12-06', TODAY, HALF_TILE)).toEqual({
      from: '2025-12-01',
      to: TODAY,
    })
  })

  it('fills a tile wider than a short range with earlier 18px weeks', () => {
    // 31 weeks ending on the week of 30 Nov start on Mon 4 May.
    expect(heatmapFetchWindow('2026-09-06', TODAY, HALF_TILE)).toEqual({
      from: '2026-05-04',
      to: TODAY,
    })
  })

  it('uses the range alone before the tile is measured', () => {
    expect(heatmapFetchWindow('2026-09-05', TODAY, Number.NaN)).toEqual({
      from: '2026-08-31',
      to: TODAY,
    })
  })
})

describe('heatmapGridWindow', () => {
  it('starts "All time" on the first entry\'s Monday', () => {
    // Thu 1 Jan 2026 is in the week of Mon 29 Dec 2025.
    expect(heatmapGridWindow(null, TODAY, HALF_TILE, '2026-01-01')).toEqual({
      from: '2025-12-29',
      to: TODAY,
    })
  })

  it('fills the tile when "All time" is shorter than it', () => {
    expect(heatmapGridWindow(null, TODAY, HALF_TILE, '2026-11-02')).toEqual({
      from: '2026-05-04',
      to: TODAY,
    })
  })

  it('starts "All time" on today\'s week with no entries and no width', () => {
    expect(heatmapGridWindow(null, TODAY, Number.NaN, null)).toEqual({
      from: '2026-11-30',
      to: TODAY,
    })
  })

  it('matches the fetch window for a dated range', () => {
    expect(
      heatmapGridWindow('2025-12-06', TODAY, HALF_TILE, '2026-01-01'),
    ).toEqual({
      from: '2025-12-01',
      to: TODAY,
    })
  })
})

describe('heatmapCellSize', () => {
  it('keeps 18px cells when the weeks fit', () => {
    expect(heatmapCellSize(HALF_TILE, 31)).toEqual({ cell: 18, gap: 3 })
  })

  it('shrinks a year to fit a half-width tile', () => {
    const { cell, gap } = heatmapCellSize(HALF_TILE, 53)
    expect({ cell, gap }).toEqual({ cell: 10, gap: 2 })
    expect(53 * (cell + gap) - gap).toBeLessThanOrEqual(HALF_TILE - 32)
  })

  it('keeps the 3px gap for a small shrink', () => {
    const { cell, gap } = heatmapCellSize(HALF_TILE, 40)
    expect(gap).toBe(3)
    expect(cell).toBe(13)
    expect(40 * (cell + gap) - gap).toBeLessThanOrEqual(HALF_TILE - 32)
  })

  it('stops at 10px, leaving the rest to scroll', () => {
    expect(heatmapCellSize(HALF_TILE, 152)).toEqual({ cell: 10, gap: 2 })
    expect(heatmapCellSize(303, 53)).toEqual({ cell: 10, gap: 2 })
  })

  it('uses 18px for an unmeasured box or an empty grid', () => {
    expect(heatmapCellSize(Number.NaN, 53)).toEqual({ cell: 18, gap: 3 })
    expect(heatmapCellSize(0, 53)).toEqual({ cell: 18, gap: 3 })
    expect(heatmapCellSize(HALF_TILE, 0)).toEqual({ cell: 18, gap: 3 })
  })
})

describe('daysBetween', () => {
  it('counts whole days across a DST change', () => {
    expect(daysBetween('2026-03-28', '2026-03-30')).toBe(2)
    expect(daysBetween('2025-12-01', '2026-12-06')).toBe(370)
  })
})
