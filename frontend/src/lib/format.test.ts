import { describe, expect, it } from 'vitest'
import { formatCompactCopper, formatCopperText, formatDuration, formatPct, gscToCopper, minutesToLabel, relativeTime, splitCopper } from './format'
import { qs } from './api'

describe('money formatting (integer copper)', () => {
  it('splits copper into gold/silver/copper', () => {
    expect(splitCopper(123456)).toEqual({ g: 12, s: 34, c: 56, negative: false })
    expect(splitCopper(-250)).toEqual({ g: 0, s: 2, c: 50, negative: true })
  })
  it('converts g/s/c back to copper', () => {
    expect(gscToCopper(1, 0, 0)).toBe(10000)
    expect(gscToCopper(0, 1, 0)).toBe(100)
    expect(gscToCopper(12, 34, 56)).toBe(123456)
  })
  it('formats text and null as unknown (never zero)', () => {
    expect(formatCopperText(123456)).toBe('12g 34s 56c')
    expect(formatCopperText(5)).toBe('5c')
    expect(formatCopperText(null)).toBe('—')
    expect(formatCopperText(-10050)).toBe('-1g 0s 50c')
  })
  it('compacts for chart axes', () => {
    expect(formatCompactCopper(25_000_000)).toMatch(/k g$/)
    expect(formatCompactCopper(50_000)).toBe('5g')
    expect(formatCompactCopper(500)).toBe('5s')
    expect(formatCompactCopper(7)).toBe('7c')
  })
})

describe('other formatters', () => {
  it('formats percentages with sign', () => {
    expect(formatPct(12.345)).toBe('+12,3%')
    expect(formatPct(-3)).toBe('-3,0%')
    expect(formatPct(null)).toBe('—')
  })
  it('formats durations and relative time', () => {
    expect(formatDuration(0)).toBe('pronto')
    expect(formatDuration(3600 * 22 + 60 * 5)).toBe('22h 05m')
    expect(formatDuration(86400 * 2 + 3600)).toBe('2d 1h')
    expect(minutesToLabel(90)).toBe('1h 30min')
    const now = Date.now()
    expect(relativeTime(now - 30_000, now)).toBe('agora')
    expect(relativeTime(now - 5 * 60_000, now)).toBe('5 min atrás')
    expect(relativeTime(null)).toBe('nunca')
  })
  it('builds query strings skipping empty values', () => {
    expect(qs({ a: 1, b: '', c: undefined, d: null, e: false, f: 'x y' })).toBe('?a=1&e=false&f=x+y')
    expect(qs({})).toBe('')
  })
})
