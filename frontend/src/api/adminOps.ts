/** P6 管理运维 API：概览、审计、批量重判与榜单重建。 */

import { apiFetch, type UnauthorizedOptions } from './http'

export interface OverviewQueue {
  pending_runs: number
  queued_runs: number
  running_runs: number
  retrying_runs: number
  unpublished_outbox: number
  oldest_queued_seconds: number | null
  unacknowledged_system_errors: number
}

export interface RecentSystemError {
  run_id: string
  submission_id: string
  internal_error_code: string | null
  finished_at: string | null
}

export interface JudgeProbe {
  status: 'ok' | 'unavailable'
  version: string | null
  latency_ms: number | null
  error: string | null
}

export interface AdminOverview {
  generated_at: string
  queue: OverviewQueue
  recent_system_errors: RecentSystemError[]
  judge: JudgeProbe
}

export interface AuditLogItem {
  id: string
  actor_id: string | null
  actor_username: string | null
  action: string
  object_type: string
  object_id: string
  reason: string | null
  request_id: string | null
  summary: string
  created_at: string
}

export interface JudgeRunItem {
  id: string
  submission_id: string
  contest_id: string | null
  user_id: string
  problem_id: string
  generation: number
  state: string
  verdict: string | null
  attempt_count: number
  internal_error_code: string | null
  queued_at: string | null
  started_at: string | null
  finished_at: string | null
  heartbeat_at: string | null
  lease_expires_at: string | null
  se_acknowledged_at: string | null
}

export interface BatchRejudgeItem {
  submission_id: string
  status: 'accepted' | 'failed'
  run_id: string | null
  generation: number | null
  error_code: string | null
  error_message: string | null
}

export interface BatchRejudgeResponse {
  batch_id: string
  status: 'completed'
  total: number
  succeeded: number
  failed: number
  items: BatchRejudgeItem[]
  created_at: string
  finished_at: string | null
}

export interface RebuildResponse {
  scope: 'practice' | 'contest'
  contest_id: string | null
  entries: number
  rebuilt_at: string
}

export interface Page<T> {
  items: T[]
  page: number
  page_size: number
  total: number
}

export function getAdminOverview(options: UnauthorizedOptions = {}): Promise<AdminOverview> {
  return apiFetch('/admin/overview', options)
}

export function listAuditLogs(params: {
  page?: number
  page_size?: number
  action?: string
  object_type?: string
}, options: UnauthorizedOptions = {}): Promise<Page<AuditLogItem>> {
  return apiFetch('/admin/audit-logs', { ...options, query: params })
}

export function listJudgeRuns(params: {
  page?: number
  page_size?: number
  state?: string
  verdict?: string
  contest_id?: string
}): Promise<Page<JudgeRunItem>> {
  return apiFetch('/admin/judge-runs', { query: params })
}

export function createRejudgeBatch(
  ids: string[],
  reason: string | null,
  csrf: string,
  idempotencyKey: string
): Promise<BatchRejudgeResponse> {
  return apiFetch('/admin/rejudge-batches', {
    method: 'POST',
    csrf,
    headers: { 'Idempotency-Key': idempotencyKey },
    body: { submission_ids: ids, reason },
  })
}

export function getRejudgeBatch(batchId: string): Promise<BatchRejudgeResponse> {
  return apiFetch(`/admin/rejudge-batches/${batchId}`)
}

export function rebuildPractice(csrf: string): Promise<RebuildResponse> {
  return apiFetch('/admin/rankings/practice/rebuild', { method: 'POST', csrf })
}

export function rebuildContest(contestId: string, csrf: string): Promise<RebuildResponse> {
  return apiFetch(`/admin/contests/${contestId}/standings/rebuild`, {
    method: 'POST',
    csrf,
  })
}
