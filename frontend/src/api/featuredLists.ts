import { apiFetch, type UnauthorizedOptions } from './http'
import type { components } from './schema'

type S = components['schemas']
export type FeaturedListSummary = S['FeaturedListSummary']
export type FeaturedListDetail = S['FeaturedListDetail']

const publicBase = '/featured-lists'
const adminBase = '/admin/featured-lists'

export function listFeaturedLists(options: UnauthorizedOptions = {}, admin = false): Promise<S['FeaturedListCatalog']> {
  return apiFetch(admin ? adminBase : publicBase, options)
}

export function getFeaturedList(id: string, page: number, options: UnauthorizedOptions): Promise<FeaturedListDetail> {
  return apiFetch(`${publicBase}/${encodeURIComponent(id)}`, { ...options, query: { page } })
}

export function saveFeaturedList(
  id: string | null, name: string, csrf: string, options: UnauthorizedOptions,
): Promise<S['FeaturedListRef'] | undefined> {
  return apiFetch(id ? `${adminBase}/${encodeURIComponent(id)}` : adminBase, {
    ...options, method: id ? 'PATCH' : 'POST', csrf, body: { name },
  })
}

export function deleteFeaturedList(id: string, csrf: string, options: UnauthorizedOptions): Promise<void> {
  return apiFetch(`${adminBase}/${encodeURIComponent(id)}`, { ...options, method: 'DELETE', csrf })
}
