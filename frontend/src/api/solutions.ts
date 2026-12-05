import { apiFetch, type UnauthorizedOptions } from './http'
import type { components } from './schema'

type Schemas = components['schemas']
export type SolutionItem = Schemas['SolutionItem']
export type SolutionPage = Schemas['SolutionPage']
export type SolutionWrite = Schemas['SolutionWrite']

function endpoint(slug: string) {
  return `/problems/${encodeURIComponent(slug)}/solutions`
}

export function listSolutions(slug: string, page: number, signal?: AbortSignal): Promise<SolutionPage> {
  return apiFetch(endpoint(slug), { query: { page }, notifyUnauthorized: false, signal })
}

export function saveSolution(
  slug: string,
  body: SolutionWrite,
  csrf: string,
  options: UnauthorizedOptions,
): Promise<SolutionItem> {
  return apiFetch(`${endpoint(slug)}/me`, { method: 'PUT', body, csrf, ...options })
}

export function deleteSolution(
  slug: string,
  id: string,
  csrf: string,
  options: UnauthorizedOptions,
): Promise<void> {
  return apiFetch(`${endpoint(slug)}/${encodeURIComponent(id)}`, { method: 'DELETE', csrf, ...options })
}
