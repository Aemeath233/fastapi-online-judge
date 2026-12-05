/** 练习排行榜接口（API_CONTRACT §8）。 */

import { apiFetch, type UnauthorizedOptions } from './http'
import type { components } from './schema'

type S = components['schemas']

export type PracticeRankingEntry = S['PracticeRankingEntry']
export type PracticeRankingResponse = S['PracticeRankingResponse']

export interface PracticeRankingParams {
  page?: number
  page_size?: number
  include_zero?: boolean
}

export function getPracticeRankings(
  params: PracticeRankingParams = {},
  options: UnauthorizedOptions = {},
): Promise<PracticeRankingResponse> {
  return apiFetch('/rankings/practice', {
    ...options,
    query: {
      page: params.page,
      page_size: params.page_size,
      include_zero: params.include_zero === undefined ? undefined : String(params.include_zero),
    },
  })
}
