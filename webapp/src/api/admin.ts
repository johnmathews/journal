import type { MoodDimensionsReloadSummary } from '@/types/settings'
import { apiFetch } from './client'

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
