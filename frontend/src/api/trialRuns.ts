import { apiFetch, type UnauthorizedOptions } from './http'
import type { components } from './schema'

type S = components['schemas']
export type TrialRunRequest = S['TrialRunRequest']
export type TrialRunResult = S['TrialRunResult']

export function startTrialRun(
  slug: string, body: TrialRunRequest, csrf: string, options: UnauthorizedOptions,
): Promise<S['TrialRunAccepted']> {
  return apiFetch(`/problems/${encodeURIComponent(slug)}/trial-runs`, {
    method: 'POST', body, csrf, ...options,
  })
}

export function getTrialRun(id: string, signal?: AbortSignal): Promise<TrialRunResult> {
  return apiFetch(`/trial-runs/${encodeURIComponent(id)}`, { notifyUnauthorized: false, signal })
}
