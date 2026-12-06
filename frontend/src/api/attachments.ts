const api = '/api/v1'

export function practiceAttachmentPath(slug: string, version: string): string {
  return `${api}/problems/${encodeURIComponent(slug)}/attachments/${encodeURIComponent(version)}`
}

export function contestAttachmentPath(contest: string, label: string, version: string): string {
  return `${api}/contests/${encodeURIComponent(contest)}/problems/${encodeURIComponent(label)}/attachments/${encodeURIComponent(version)}`
}

export function adminAttachmentPath(version: string): string {
  return `${api}/admin/versions/${encodeURIComponent(version)}/attachments`
}

export function attachmentName(value: string): boolean {
  return /^[A-Za-z0-9][A-Za-z0-9_.-]{0,74}\.[A-Za-z0-9]{1,4}$/.test(value)
}

export const ATTACHMENT_IMAGES: Record<string, string> = {
  png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif', webp: 'image/webp',
}
export const ATTACHMENT_EXTENSIONS = [...Object.keys(ATTACHMENT_IMAGES), 'pdf', 'txt', 'csv', 'zip']

export function attachmentExtension(name: string): string {
  return name.slice(name.lastIndexOf('.') + 1).toLowerCase()
}

export function readAttachment(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result !== 'string' || !reader.result.includes(',')) {
        reject(new Error(`无法读取 ${file.name}`))
        return
      }
      resolve(reader.result.slice(reader.result.indexOf(',') + 1))
    }
    reader.onerror = reader.onabort = () => reject(new Error(`无法读取 ${file.name}`))
    reader.readAsDataURL(file)
  })
}
