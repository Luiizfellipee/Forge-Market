/** Domain components shared across pages. */
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, Inbox, Loader2, Search } from 'lucide-react'
import * as React from 'react'
import { api, errorMessage } from '@/lib/api'
import { displayPrefs, formatNumber, formatPct, gscToCopper, relativeTime, splitCopper } from '@/lib/format'
import { cn } from '@/lib/utils'
import { Button } from './ui/button'
import { Popover, PopoverAnchor, PopoverContent, Tip } from './ui/overlays'
import { Badge, Input, Skeleton } from './ui/primitives'

// ---------------------------------------------------------------- Money
export function Money({ copper, className, signed, colorize, compact }: { copper: number | null | undefined; className?: string; signed?: boolean; colorize?: boolean; compact?: boolean }) {
  if (copper === null || copper === undefined || Number.isNaN(copper)) return <span className={cn('text-muted', className)}>—</span>
  const { g, s, c, negative } = splitCopper(copper)
  const tone = colorize ? (copper > 0 ? 'text-profit' : copper < 0 ? 'text-loss' : '') : negative ? 'text-loss' : ''
  const sign = negative ? '−' : signed && copper > 0 ? '+' : ''
  if (displayPrefs.moneyFormat === 'gold') {
    return (
      <span className={cn('num whitespace-nowrap', tone, className)} title={`${copper.toLocaleString('pt-BR')} cobre`}>
        {sign}
        {(Math.abs(copper) / 10_000).toLocaleString('pt-BR', { minimumFractionDigits: compact ? 2 : 4, maximumFractionDigits: compact ? 2 : 4 })}
        <span className="ml-[1px] text-[0.8em] font-semibold" style={{ color: 'var(--coin-gold)' }}>g</span>
      </span>
    )
  }
  const showSilver = (!compact || g < 100) && (g > 0 || s > 0)
  const showCopper = !compact || g === 0
  return (
    <span className={cn('num inline-flex items-baseline gap-[3px] whitespace-nowrap', tone, className)} title={`${copper.toLocaleString('pt-BR')} cobre`}>
      {sign && <span>{sign}</span>}
      {g > 0 && (
        <span>
          {g.toLocaleString('pt-BR')}
          <span className="ml-[1px] text-[0.8em] font-semibold" style={{ color: 'var(--coin-gold)' }}>g</span>
        </span>
      )}
      {showSilver && (
        <span>
          {s}
          <span className="ml-[1px] text-[0.8em] font-semibold" style={{ color: 'var(--coin-silver)' }}>s</span>
        </span>
      )}
      {showCopper && (
        <span>
          {c}
          <span className="ml-[1px] text-[0.8em] font-semibold" style={{ color: 'var(--coin-copper)' }}>c</span>
        </span>
      )}
    </span>
  )
}

/** Gold/silver/copper input that emits integer copper (or null when empty). */
export function MoneyInput({ value, onChange, placeholder, className, id }: { value: number | null | undefined; onChange: (v: number | null) => void; placeholder?: string; className?: string; id?: string }) {
  const parts = value === null || value === undefined ? null : splitCopper(value)
  const [g, setG] = React.useState(parts ? String(parts.g) : '')
  const [s, setS] = React.useState(parts ? String(parts.s) : '')
  const [c, setC] = React.useState(parts ? String(parts.c) : '')
  React.useEffect(() => {
    const p = value === null || value === undefined ? null : splitCopper(value)
    const current = g === '' && s === '' && c === '' ? null : gscToCopper(Number(g), Number(s), Number(c))
    if (current !== value) {
      setG(p ? String(p.g) : '')
      setS(p ? String(p.s) : '')
      setC(p ? String(p.c) : '')
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value])
  const emit = (ng: string, ns: string, nc: string) => {
    if (ng === '' && ns === '' && nc === '') onChange(null)
    else onChange(gscToCopper(Number(ng) || 0, Number(ns) || 0, Number(nc) || 0))
  }
  const cell = (val: string, set: (v: string) => void, unit: string, color: string, max?: number, which?: 'g' | 's' | 'c') => (
    <div className="relative flex-1">
      <Input
        id={which === 'g' ? id : undefined}
        inputMode="numeric"
        value={val}
        placeholder={which === 'g' ? placeholder ?? '0' : '0'}
        aria-label={unit === 'g' ? 'ouro' : unit === 's' ? 'prata' : 'cobre'}
        onChange={(e) => {
          let v = e.target.value.replace(/[^0-9]/g, '')
          if (max !== undefined && v !== '' && Number(v) > max) v = String(max)
          set(v)
          emit(which === 'g' ? v : g, which === 's' ? v : s, which === 'c' ? v : c)
        }}
        className="pr-6 num"
      />
      <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-xs font-semibold" style={{ color }}>
        {unit}
      </span>
    </div>
  )
  return (
    <div className={cn('flex gap-1.5', className)}>
      {cell(g, setG, 'g', 'var(--coin-gold)', undefined, 'g')}
      {cell(s, setS, 's', 'var(--coin-silver)', 99, 's')}
      {cell(c, setC, 'c', 'var(--coin-copper)', 99, 'c')}
    </div>
  )
}

// ---------------------------------------------------------------- Items
export function ItemIcon({ url, quality, size = 28, className }: { url?: string | null; quality?: string | null; size?: number; className?: string }) {
  const [failed, setFailed] = React.useState(false)
  return (
    <span
      className={cn('inline-flex shrink-0 items-center justify-center overflow-hidden rounded-[5px] border bg-surface-3', quality ? `border-q-${quality}` : 'border-border', className)}
      style={{ width: size, height: size }}
    >
      {url && !failed ? (
        <img src={url} alt="" width={size} height={size} loading="lazy" onError={() => setFailed(true)} className="h-full w-full object-cover" />
      ) : (
        <span className="text-[10px] text-muted">?</span>
      )}
    </span>
  )
}

export function ItemName({ name, quality, icon, size = 26, sub, className }: { name: string; quality?: string | null; icon?: string | null; size?: number; sub?: React.ReactNode; className?: string }) {
  return (
    <span className={cn('flex min-w-0 items-center gap-2.5', className)}>
      <ItemIcon url={icon} quality={quality} size={size} />
      <span className="min-w-0">
        <span className={cn('block truncate font-medium', quality ? `q-${quality}` : '')}>{name}</span>
        {sub && <span className="block truncate text-[11px] text-muted">{sub}</span>}
      </span>
    </span>
  )
}

interface SearchItem {
  id: number
  name: string
  icon_url: string | null
  quality: string | null
  is_custom: boolean
}

/** Autocomplete over the whole item catalog (server-side). */
export function ItemSearch({ onSelect, placeholder = 'Buscar item por nome ou ID…', className, autoFocus }: { onSelect: (item: SearchItem) => void; placeholder?: string; className?: string; autoFocus?: boolean }) {
  const [q, setQ] = React.useState('')
  const [open, setOpen] = React.useState(false)
  const [debounced, setDebounced] = React.useState('')
  React.useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 200)
    return () => clearTimeout(t)
  }, [q])
  const { data, isFetching } = useQuery({
    queryKey: ['item-search', debounced],
    queryFn: () => api.get<{ items: SearchItem[] }>('/items/search', { q: debounced, limit: 12 }),
    enabled: debounced.length >= 2,
    staleTime: 60_000,
  })
  return (
    <Popover open={open && debounced.length >= 2} onOpenChange={setOpen}>
      <PopoverAnchor asChild>
        <div className={cn('relative', className)}>
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
          <Input
            value={q}
            autoFocus={autoFocus}
            placeholder={placeholder}
            className="pl-8"
            onChange={(e) => {
              setQ(e.target.value)
              setOpen(true)
            }}
            onFocus={() => setOpen(true)}
          />
          {isFetching && <Loader2 className="absolute right-2.5 top-1/2 h-4 w-4 -translate-y-1/2 animate-spin text-muted" />}
        </div>
      </PopoverAnchor>
      <PopoverContent className="w-[var(--radix-popover-trigger-width)] min-w-72 max-h-80 overflow-y-auto" onOpenAutoFocus={(e) => e.preventDefault()}>
        {data?.items.length === 0 && <p className="px-3 py-2 text-xs text-muted">Nenhum item encontrado.</p>}
        {data?.items.map((it) => (
          <button
            key={it.id}
            type="button"
            className="flex w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-surface-3 cursor-pointer"
            onClick={() => {
              onSelect(it)
              setQ('')
              setOpen(false)
            }}
          >
            <ItemName name={it.name} quality={it.quality} icon={it.icon_url} size={22} />
            <span className="num text-[11px] text-muted">{it.is_custom ? 'custom' : `#${it.id}`}</span>
          </button>
        ))}
      </PopoverContent>
    </Popover>
  )
}

// ---------------------------------------------------------------- Badges / indicators
export function LiquidityBadge({ score, label }: { score: number | null | undefined; label?: string }) {
  if (score === null || score === undefined) return <Badge variant="outline">Sem dados</Badge>
  const l = label ?? (score >= 70 ? 'Alta' : score >= 40 ? 'Média' : score >= 15 ? 'Baixa' : 'Muito baixa')
  const color = score >= 70 ? 'var(--profit)' : score >= 40 ? 'var(--gold)' : score >= 15 ? 'var(--warn)' : 'var(--loss)'
  return (
    <Tip content={<>Índice de liquidez {score}/100 — heurística baseada em volume 24h, oferta, recência da última venda e confiança dos dados.</>}>
      <span className="inline-flex items-center gap-1.5 text-xs whitespace-nowrap">
        <span className="relative h-1.5 w-10 overflow-hidden rounded-full bg-surface-3">
          <span className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${score}%`, background: color }} />
        </span>
        <span className="text-text-2">{l}</span>
      </span>
    </Tip>
  )
}

/** Sold volume with confirmed vs estimated split. Estimates are never shown as confirmed sales. */
export function SalesCell({ vol, sure, commodity }: { vol: number | null | undefined; sure: number | null | undefined; commodity?: boolean | null }) {
  if (vol === null || vol === undefined) return <span className="text-muted">sem dados</span>
  const confirmed = commodity === false ? 0 : sure
  return (
    <Tip
      content={
        commodity === false ? (
          <>Item não-commodity: todas as vendas são <b>estimadas</b>.</>
        ) : confirmed === null || confirmed === undefined ? (
          <>Volume estimado (confirmações indisponíveis neste período).</>
        ) : (
          <>
            {formatNumber(confirmed)} confirmadas + {formatNumber(vol - confirmed)} estimadas
          </>
        )
      }
    >
      <span className="num inline-flex items-baseline gap-1 whitespace-nowrap">
        <span>~{formatNumber(vol)}</span>
        {commodity !== false && confirmed !== null && confirmed !== undefined && vol > 0 && <span className="text-[11px] text-profit">({formatNumber(confirmed)} ✓)</span>}
        {commodity === false && <span className="text-[10px] uppercase text-warn">est.</span>}
      </span>
    </Tip>
  )
}

export function Delta({ pct, className }: { pct: number | null | undefined; className?: string }) {
  if (pct === null || pct === undefined) return <span className={cn('text-muted', className)}>—</span>
  const up = pct > 0
  const Icon = up ? ArrowUp : ArrowDown
  return (
    <span className={cn('num inline-flex items-center gap-0.5 text-xs', pct === 0 ? 'text-muted' : up ? 'text-profit' : 'text-loss', className)}>
      {pct !== 0 && <Icon className="h-3 w-3" />}
      {formatPct(pct)}
    </span>
  )
}

export function Pct({ value, className }: { value: number | null | undefined; className?: string }) {
  if (value === null || value === undefined) return <span className={cn('text-muted', className)}>—</span>
  return <span className={cn('num', value > 0 ? 'text-profit' : value < 0 ? 'text-loss' : 'text-text-2', className)}>{value.toLocaleString('pt-BR', { maximumFractionDigits: 1, minimumFractionDigits: 1 })}%</span>
}

export function LastSold({ t, price }: { t: number | null | undefined; price?: number | null }) {
  if (!t) return <span className="text-muted">sem registro</span>
  return (
    <span className="flex flex-col leading-tight">
      <span className="text-xs text-text-2">{relativeTime(t)}</span>
      {price ? <Money copper={price} className="text-[11px] text-muted" /> : null}
    </span>
  )
}

// ---------------------------------------------------------------- Sparkline (inline SVG)
export function Sparkline({ values, width = 84, height = 24, className }: { values: (number | null)[] | null | undefined; width?: number; height?: number; className?: string }) {
  const pts = (values ?? []).map((v, i) => [i, v] as const).filter((p): p is readonly [number, number] => p[1] !== null)
  if (pts.length < 2) return <span className="text-[11px] text-muted">—</span>
  const n = (values ?? []).length - 1 || 1
  const ys = pts.map((p) => p[1])
  const min = Math.min(...ys)
  const max = Math.max(...ys)
  const span = max - min || 1
  const d = pts.map(([i, v], k) => `${k ? 'L' : 'M'}${((i / n) * (width - 2) + 1).toFixed(1)},${(height - 2 - ((v - min) / span) * (height - 4)).toFixed(1)}`).join(' ')
  const up = ys[ys.length - 1] >= ys[0]
  return (
    <svg width={width} height={height} className={className} aria-hidden>
      <path d={d} fill="none" stroke={up ? 'var(--profit)' : 'var(--loss)'} strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  )
}

// ---------------------------------------------------------------- Layout helpers
export function PageHeader({ title, description, actions, icon }: { title: string; description?: React.ReactNode; actions?: React.ReactNode; icon?: React.ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="flex items-center gap-2.5 text-xl font-semibold tracking-tight text-text">
          {icon && <span className="text-gold [&_svg]:h-5 [&_svg]:w-5">{icon}</span>}
          {title}
        </h1>
        {description && <p className="mt-1 text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function StatCard({ label, value, sub, icon, tone, loading }: { label: string; value: React.ReactNode; sub?: React.ReactNode; icon?: React.ReactNode; tone?: 'profit' | 'loss' | 'gold'; loading?: boolean }) {
  return (
    <div className="rounded-lg border border-border bg-surface px-4 py-3.5">
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-muted">{label}</span>
        {icon && <span className="text-muted [&_svg]:h-4 [&_svg]:w-4">{icon}</span>}
      </div>
      {loading ? (
        <Skeleton className="mt-2 h-7 w-24" />
      ) : (
        <div className={cn('mt-1.5 text-2xl font-semibold tracking-tight num', tone === 'profit' && 'text-profit', tone === 'loss' && 'text-loss', tone === 'gold' && 'text-gold')}>{value}</div>
      )}
      {sub && <div className="mt-1 text-xs text-muted">{sub}</div>}
    </div>
  )
}

export function EmptyState({ title, description, action, icon }: { title: string; description?: React.ReactNode; action?: React.ReactNode; icon?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
      <span className="text-muted [&_svg]:h-8 [&_svg]:w-8">{icon ?? <Inbox />}</span>
      <p className="font-medium text-text">{title}</p>
      {description && <p className="max-w-md text-sm text-muted">{description}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center gap-2 px-6 py-10 text-center">
      <AlertTriangle className="h-7 w-7 text-loss" />
      <p className="font-medium">Não foi possível carregar os dados</p>
      <p className="max-w-md text-sm text-muted">{errorMessage(error)}</p>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry} className="mt-1">
          Tentar novamente
        </Button>
      )}
    </div>
  )
}

export function TableSkeleton({ rows = 8, cols = 6 }: { rows?: number; cols?: number }) {
  return (
    <div className="space-y-2 p-4">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="flex gap-3">
          {Array.from({ length: cols }).map((__, j) => (
            <Skeleton key={j} className={cn('h-6', j === 0 ? 'w-48' : 'flex-1')} />
          ))}
        </div>
      ))}
    </div>
  )
}

export function Pagination({ page, pages, total, onPage, pageSize }: { page: number; pages: number; total: number; onPage: (p: number) => void; pageSize: number }) {
  if (total === 0) return null
  const from = (page - 1) * pageSize + 1
  const to = Math.min(total, page * pageSize)
  return (
    <div className="flex items-center justify-between gap-3 border-t border-border px-4 py-2.5 text-xs text-muted">
      <span className="num">
        {formatNumber(from)}–{formatNumber(to)} de {formatNumber(total)}
      </span>
      <div className="flex items-center gap-1">
        <Button variant="ghost" size="icon-sm" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Página anterior">
          <ChevronLeft />
        </Button>
        <span className="num px-2 text-text-2">
          {page} / {pages}
        </span>
        <Button variant="ghost" size="icon-sm" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Próxima página">
          <ChevronRight />
        </Button>
      </div>
    </div>
  )
}

export function SortHeader<T extends string>({ label, field, sort, order, onSort, className, align = 'left' }: { label: string; field: T; sort: T; order: 'asc' | 'desc'; onSort: (f: T) => void; className?: string; align?: 'left' | 'right' }) {
  const active = sort === field
  const Icon = !active ? ArrowUpDown : order === 'asc' ? ArrowUp : ArrowDown
  return (
    <button
      type="button"
      onClick={() => onSort(field)}
      className={cn('inline-flex items-center gap-1 uppercase tracking-wider hover:text-text cursor-pointer', active && 'text-gold', align === 'right' && 'flex-row-reverse', className)}
    >
      {label}
      <Icon className="h-3 w-3" />
    </button>
  )
}

export function useSort<T extends string>(initial: T, initialOrder: 'asc' | 'desc' = 'desc') {
  const [sort, setSort] = React.useState<T>(initial)
  const [order, setOrder] = React.useState<'asc' | 'desc'>(initialOrder)
  const onSort = (f: T) => {
    if (f === sort) setOrder((o) => (o === 'asc' ? 'desc' : 'asc'))
    else {
      setSort(f)
      setOrder(f === ('name' as T) ? 'asc' : 'desc')
    }
  }
  return { sort, order, onSort }
}

export function useDebounced<T>(value: T, delay = 250): T {
  const [v, setV] = React.useState(value)
  React.useEffect(() => {
    const t = setTimeout(() => setV(value), delay)
    return () => clearTimeout(t)
  }, [value, delay])
  return v
}
