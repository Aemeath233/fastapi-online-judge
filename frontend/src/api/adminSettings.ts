import { apiFetch, type UnauthorizedOptions } from './http'
import type { components } from './schema'

type Schemas = components['schemas']
export type SmtpSettings = Schemas['SmtpSettingsResponse']
export type SmtpSettingsInput = Schemas['SmtpSettingsRequest']

export function getSmtpSettings(options: UnauthorizedOptions = {}): Promise<SmtpSettings> {
  return apiFetch('/admin/settings/smtp', options)
}

export function saveSmtpSettings(
  body: SmtpSettingsInput,
  csrf: string,
  options: UnauthorizedOptions = {},
): Promise<SmtpSettings> {
  return apiFetch('/admin/settings/smtp', { ...options, method: 'PUT', body, csrf })
}

export function sendSmtpTest(
  recipient: string,
  csrf: string,
  options: UnauthorizedOptions = {},
): Promise<void> {
  return apiFetch('/admin/settings/smtp/test', {
    ...options,
    method: 'POST',
    body: { recipient },
    csrf,
  })
}
