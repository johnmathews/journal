import { apiFetch } from './client'

/**
 * Summary returned by `POST /api/admin/reload/mood-dimensions`.
 *
 * `dimensions` is the list of dimension names freshly loaded from the
 * TOML, in file order.
 */
export interface MoodDimensionsReloadSummary {
  reloaded: 'mood-dimensions'
  dimension_count: number
  dimensions: string[]
  reloaded_at: string
}

/**
 * Trigger a reload of the mood-dimensions TOML and rebuild the
 * `MoodScoringService`. Returns 409 (translated to ApiRequestError) if
 * the server has `JOURNAL_ENABLE_MOOD_SCORING` unset.
 */
export function reloadMoodDimensions(): Promise<MoodDimensionsReloadSummary> {
  return apiFetch<MoodDimensionsReloadSummary>(
    '/api/admin/reload/mood-dimensions',
    { method: 'POST' },
  )
}
