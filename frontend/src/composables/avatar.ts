export type AvatarColor = 'sky' | 'indigo' | 'emerald' | 'amber' | 'rose' | 'violet' | 'slate'

export interface AvatarPreset {
  key: AvatarColor
  label: string
  gradient: string
  softBg: string
  softFg: string
}

export const AVATAR_PRESETS: AvatarPreset[] = [
  {
    key: 'sky',
    label: '天空蓝',
    gradient: 'linear-gradient(135deg, #38bdf8, #0284c7)',
    softBg: '#e0f2fe',
    softFg: '#0369a1',
  },
  {
    key: 'indigo',
    label: '极客靛',
    gradient: 'linear-gradient(135deg, #6366f1, #4338ca)',
    softBg: '#e0e7ff',
    softFg: '#3730a3',
  },
  {
    key: 'emerald',
    label: '青翠绿',
    gradient: 'linear-gradient(135deg, #34d399, #059669)',
    softBg: '#d1fae5',
    softFg: '#047857',
  },
  {
    key: 'amber',
    label: '琥珀橙',
    gradient: 'linear-gradient(135deg, #fbbf24, #d97706)',
    softBg: '#fef3c7',
    softFg: '#b45309',
  },
  {
    key: 'rose',
    label: '珊瑚粉',
    gradient: 'linear-gradient(135deg, #fb7185, #e11d48)',
    softBg: '#ffe4e6',
    softFg: '#be123c',
  },
  {
    key: 'violet',
    label: '星云紫',
    gradient: 'linear-gradient(135deg, #a78bfa, #7c3aed)',
    softBg: '#ede9fe',
    softFg: '#6d28d9',
  },
  {
    key: 'slate',
    label: '石板灰',
    gradient: 'linear-gradient(135deg, #64748b, #334155)',
    softBg: '#e2e8f0',
    softFg: '#334155',
  },
]

const presetMap = new Map<string, AvatarPreset>(AVATAR_PRESETS.map((item) => [item.key, item]))

export function resolveAvatarPreset(color?: string | null): AvatarPreset {
  return (color && presetMap.get(color)) || AVATAR_PRESETS[0]
}

export function avatarStyle(color?: string | null): Record<string, string> {
  const preset = resolveAvatarPreset(color)
  return {
    background: preset.gradient,
    color: '#ffffff',
  }
}

export function avatarInitial(name?: string | null, fallback = 'U'): string {
  return name?.trim().slice(0, 1).toUpperCase() || fallback
}
