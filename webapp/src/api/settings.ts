import type {
  HealthResponse,
  PricingEntry,
  PricingUpdateResponse,
  RuntimeSettingsUpdateResponse,
  ServerSettings,
} from '@/types/settings'
import { apiFetch } from './client'

export function fetchSettings(): Promise<ServerSettings> {
  return apiFetch<ServerSettings>('/api/settings')
}

export async function fetchHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>('/api/health')
}

export function updateRuntimeSettings(
  changes: Record<string, boolean | string>,
): Promise<RuntimeSettingsUpdateResponse> {
  return apiFetch<RuntimeSettingsUpdateResponse>('/api/settings/runtime', {
    method: 'PATCH',
    body: JSON.stringify(changes),
  })
}

export function updatePricing(
  changes: Record<string, Partial<PricingEntry>>,
): Promise<PricingUpdateResponse> {
  return apiFetch<PricingUpdateResponse>('/api/settings/pricing', {
    method: 'PATCH',
    body: JSON.stringify(changes),
  })
}
