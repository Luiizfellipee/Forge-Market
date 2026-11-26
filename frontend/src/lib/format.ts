/** Formatting helpers. Money is always integer copper (1g = 100s = 10 000c). */

/** Display preferences (set from user settings by the app shell). */
export const displayPrefs: { moneyFormat: 'gsc' | 'gold' } = { moneyFormat: 'gsc' }

export const COPPER_PER_GOLD = 10_000
export const COPPER_PER_SILVER = 100

export function splitCopper(copper: number): { g: number; s: number; c: number; negative: boolean } {
  const negative = copper < 0
  const abs = Math.abs(Math.round(copper))
  const g = Math.floor(abs / COPPER_PER_GOLD)
  const s = Math.floor((abs % COPPER_PER_GOLD) / COPPER_PER_SILVER)
  const c = abs % COPPER_PER_SILVER
  return { g, s, c, negative }
}

const nf = new Intl.NumberFormat('pt-BR')

export function formatCopperText(copper: number | null | undefined): string {
  if (copper === null || copper === undefined || Number.isNaN(copper)) return '—'
  const { g, s, c, negative } = splitCopper(copper)
  const parts: string[] = []
  if (g) parts.push(`${nf.format(g)}g`)
  if (g || s) parts.push(`${s}s`)
  parts.push(`${c}c`)
  return (negative ? '-' : '') + parts.join(' ')
}

export function formatGold(copper: number | null | undefined, digits = 2): string {
  if (copper === null || copper === undefined) return '—'
  return `${(copper / COPPER_PER_GOLD).toLocaleString('pt-BR', { minimumFractionDigits: digits, maximumFractionDigits: digits })}g`
}

/** Compact gold for chart axes: 1.2kg, 350g, 12s */
export function formatCompactCopper(copper: number): string {
  const g = copper / COPPER_PER_GOLD
  if (Math.abs(g) >= 1000) return `${(g / 1000).toLocaleString('pt-BR', { maximumFractionDigits: 1 })}k g`
  if (Math.abs(g) >= 1) return `${g.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}g`
  if (Math.abs(copper) >= 100) return `${Math.round(copper / 100)}s`
  return `${copper}c`
}

export function gscToCopper(g: number, s: number, c: number): number {
  return Math.round((g || 0) * COPPER_PER_GOLD + (s || 0) * COPPER_PER_SILVER + (c || 0))
}

export function formatNumber(n: number | null | undefined, digits = 0): string {
  if (n === null || n === undefined || Number.isNaN(n)) return '—'
  return n.toLocaleString('pt-BR', { maximumFractionDigits: digits, minimumFractionDigits: 0 })
}

export function formatPct(n: number | null | undefined, digits = 1): string {
  if (n === null || n === undefined || Number.isNaN(n)) return '—'
  return `${n > 0 ? '+' : ''}${n.toLocaleString('pt-BR', { maximumFractionDigits: digits, minimumFractionDigits: digits })}%`
}

export function formatPlainPct(n: number | null | undefined, digits = 1): string {
  if (n === null || n === undefined || Number.isNaN(n)) return '—'
  return `${n.toLocaleString('pt-BR', { maximumFractionDigits: digits, minimumFractionDigits: digits })}%`
}

export function formatDateTime(ms: number | string | null | undefined): string {
  if (ms === null || ms === undefined) return '—'
  const d = typeof ms === 'string' ? new Date(ms) : new Date(ms)
  return d.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export function formatDate(ms: number | string | null | undefined): string {
  if (ms === null || ms === undefined) return '—'
  return new Date(ms).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: '2-digit' })
}

export function formatTime(ms: number | string | null | undefined): string {
  if (ms === null || ms === undefined) return '—'
  return new Date(ms).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
}

export function relativeTime(ms: number | string | null | undefined, now = Date.now()): string {
  if (ms === null || ms === undefined) return 'nunca'
  const t = typeof ms === 'string' ? new Date(ms).getTime() : ms
  const diff = Math.round((now - t) / 1000)
  const abs = Math.abs(diff)
  const suffix = diff >= 0 ? 'atrás' : ''
  const prefix = diff < 0 ? 'em ' : ''
  if (abs < 60) return diff >= 0 ? 'agora' : 'em instantes'
  if (abs < 3600) return `${prefix}${Math.round(abs / 60)} min ${suffix}`.trim()
  if (abs < 86400) return `${prefix}${Math.round(abs / 3600)} h ${suffix}`.trim()
  return `${prefix}${Math.round(abs / 86400)} d ${suffix}`.trim()
}

export function formatDuration(seconds: number): string {
  if (seconds <= 0) return 'pronto'
  const d = Math.floor(seconds / 86400)
  const h = Math.floor((seconds % 86400) / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  if (d) return `${d}d ${h}h`
  if (h) return `${h}h ${m.toString().padStart(2, '0')}m`
  return `${m}m`
}

export function minutesToLabel(min: number | null | undefined): string {
  if (!min) return '—'
  const h = Math.floor(min / 60)
  const m = min % 60
  return h ? `${h}h${m ? ` ${m}min` : ''}` : `${m} min`
}
