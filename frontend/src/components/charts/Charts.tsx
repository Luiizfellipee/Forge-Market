/**
 * Chart set. Rules (dataviz checklist): one y-axis per chart, thin 2px lines, recessive grid,
 * series colors from validated tokens (--series-1/2/3), legend for ≥2 series, hover tooltip everywhere.
 * Profit/loss bars use the reserved status colors and the tooltip always states the sign in text.
 */
import type { ReactNode } from 'react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { formatCompactCopper, formatCopperText, formatDate, formatDateTime, formatNumber } from '@/lib/format'

const AXIS = { stroke: 'var(--border)', tickLine: false, axisLine: false, fontSize: 11 }

type Row = Record<string, number | null | undefined>

function ChartTooltip({ active, payload, label, money, dateOnly }: { active?: boolean; payload?: { name: string; value: number | [number, number] | null; color: string; dataKey: string }[]; label?: number; money?: string[]; dateOnly?: boolean }) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-md border border-border-strong bg-surface-3 px-3 py-2 text-xs shadow-xl">
      <div className="mb-1.5 font-medium text-text">{label ? (dateOnly ? formatDate(label) : formatDateTime(label)) : ''}</div>
      {payload.map((p) => {
        const isMoney = money?.includes(p.dataKey)
        const v = Array.isArray(p.value) ? `${formatCopperText(p.value[0])} – ${formatCopperText(p.value[1])}` : p.value === null || p.value === undefined ? '—' : isMoney ? formatCopperText(p.value) : formatNumber(p.value)
        return (
          <div key={p.dataKey} className="flex items-center justify-between gap-4">
            <span className="flex items-center gap-1.5 text-text-2">
              <span className="h-2 w-2 rounded-sm" style={{ background: p.color }} />
              {p.name}
            </span>
            <span className="num text-text">{v}</span>
          </div>
        )
      })}
    </div>
  )
}

function Frame({ height = 240, children }: { height?: number; children: ReactNode }) {
  return (
    <div style={{ width: '100%', height }}>
      <ResponsiveContainer>{children as React.ReactElement}</ResponsiveContainer>
    </div>
  )
}

const timeTick = (t: number) => new Date(t).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit' }).replace(',', '')
const dayTick = (t: number) => new Date(t).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' })

/** Price over time: lowest ask and median (both copper → one axis). */
export function PriceChart({ data, xKey = 't', daily, height }: { data: Row[]; xKey?: string; daily?: boolean; height?: number }) {
  return (
    <Frame height={height}>
      <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="var(--grid)" vertical={false} />
        <XAxis dataKey={xKey} {...AXIS} tickFormatter={daily ? dayTick : timeTick} minTickGap={40} type="number" domain={['dataMin', 'dataMax']} scale="time" />
        <YAxis {...AXIS} tickFormatter={formatCompactCopper} width={56} domain={['auto', 'auto']} />
        <Tooltip content={<ChartTooltip money={['ask', 'median', 'close']} dateOnly={daily} />} cursor={{ stroke: 'var(--border-strong)' }} />
        <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
        <Line type="monotone" dataKey={daily ? 'close' : 'ask'} name={daily ? 'Fechamento (menor preço)' : 'Menor preço'} stroke="var(--series-1)" strokeWidth={2} dot={false} connectNulls activeDot={{ r: 4, stroke: 'var(--surface)', strokeWidth: 2 }} />
        {!daily && <Line type="monotone" dataKey="median" name="Mediana" stroke="var(--series-2)" strokeWidth={2} dot={false} connectNulls activeDot={{ r: 4, stroke: 'var(--surface)', strokeWidth: 2 }} />}
      </LineChart>
    </Frame>
  )
}

/** Daily candles: high–low range as a floating bar, close as a line. */
export function CandleChart({ data, height }: { data: { d: number; low: number | null; high: number | null; close: number | null }[]; height?: number }) {
  const rows = data.map((r) => ({ ...r, range: r.low !== null && r.high !== null ? [r.low, r.high] : null }))
  return (
    <Frame height={height}>
      <ComposedChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="var(--grid)" vertical={false} />
        <XAxis dataKey="d" {...AXIS} tickFormatter={dayTick} minTickGap={30} />
        <YAxis {...AXIS} tickFormatter={formatCompactCopper} width={56} domain={['auto', 'auto']} />
        <Tooltip content={<ChartTooltip money={['range', 'close']} dateOnly />} cursor={{ fill: 'var(--surface-3)', opacity: 0.4 }} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="range" name="Faixa do dia (mín–máx)" fill="var(--series-1-soft)" radius={[4, 4, 4, 4]} maxBarSize={14} />
        <Line type="monotone" dataKey="close" name="Fechamento" stroke="var(--series-1)" strokeWidth={2} dot={false} connectNulls />
      </ComposedChart>
    </Frame>
  )
}

/** Units sold: confirmed vs estimated (stacked). Estimated = sold − confirmed. */
export function VolumeChart({ data, xKey = 't', daily, height }: { data: { [k: string]: number | null | undefined }[]; xKey?: string; daily?: boolean; height?: number }) {
  return (
    <Frame height={height ?? 200}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="var(--grid)" vertical={false} />
        <XAxis dataKey={xKey} {...AXIS} tickFormatter={daily ? dayTick : timeTick} minTickGap={40} />
        <YAxis {...AXIS} width={48} tickFormatter={(v) => formatNumber(v)} />
        <Tooltip content={<ChartTooltip dateOnly={daily} />} cursor={{ fill: 'var(--surface-3)', opacity: 0.4 }} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="confirmed" name="Confirmadas" stackId="v" fill="var(--series-1)" stroke="var(--surface)" strokeWidth={1} maxBarSize={18} />
        <Bar dataKey="estimated" name="Estimadas" stackId="v" fill="var(--series-1-soft)" stroke="var(--surface)" strokeWidth={1} radius={[4, 4, 0, 0]} maxBarSize={18} />
      </BarChart>
    </Frame>
  )
}

/** Units listed on the AH over time. Single series → no legend; the card title names it. */
export function ListedChart({ data, xKey = 't', daily, height }: { data: Row[]; xKey?: string; daily?: boolean; height?: number }) {
  return (
    <Frame height={height ?? 180}>
      <AreaChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="var(--grid)" vertical={false} />
        <XAxis dataKey={xKey} {...AXIS} tickFormatter={daily ? dayTick : timeTick} minTickGap={40} />
        <YAxis {...AXIS} width={48} tickFormatter={(v) => formatNumber(v)} />
        <Tooltip content={<ChartTooltip dateOnly={daily} />} cursor={{ stroke: 'var(--border-strong)' }} />
        <Area type="monotone" dataKey="listed" name="Quantidade anunciada" stroke="var(--series-3)" fill="var(--series-3)" fillOpacity={0.12} strokeWidth={2} connectNulls />
      </AreaChart>
    </Frame>
  )
}

/** Cost vs net sale price per unit (same unit → one axis). */
export function CostPriceChart({ data, xKey, daily, height }: { data: Row[]; xKey: string; daily?: boolean; height?: number }) {
  return (
    <Frame height={height}>
      <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="var(--grid)" vertical={false} />
        <XAxis dataKey={xKey} {...AXIS} tickFormatter={daily ? dayTick : timeTick} minTickGap={40} />
        <YAxis {...AXIS} tickFormatter={formatCompactCopper} width={56} domain={['auto', 'auto']} />
        <Tooltip content={<ChartTooltip money={['cost_unit', 'sell_price_unit', 'net_unit']} dateOnly={daily} />} />
        <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
        <Line type="monotone" dataKey="sell_price_unit" name="Preço de venda" stroke="var(--series-1)" strokeWidth={2} dot={false} connectNulls />
        <Line type="monotone" dataKey="cost_unit" name="Custo de fabricação" stroke="var(--series-2)" strokeWidth={2} dot={false} connectNulls />
      </LineChart>
    </Frame>
  )
}

/** Unit profit per period: status colors (profit/loss) – the sign is also stated in the tooltip value. */
export function ProfitBars({ data, xKey, daily, height }: { data: Row[]; xKey: string; daily?: boolean; height?: number }) {
  return (
    <Frame height={height ?? 180}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="var(--grid)" vertical={false} />
        <XAxis dataKey={xKey} {...AXIS} tickFormatter={daily ? dayTick : timeTick} minTickGap={40} />
        <YAxis {...AXIS} tickFormatter={formatCompactCopper} width={56} />
        <ReferenceLine y={0} stroke="var(--border-strong)" />
        <Tooltip content={<ChartTooltip money={['profit_unit']} dateOnly={daily} />} cursor={{ fill: 'var(--surface-3)', opacity: 0.4 }} />
        <Bar dataKey="profit_unit" name="Lucro unitário" maxBarSize={16} radius={[3, 3, 3, 3]}>
          {data.map((r, i) => (
            <Cell key={i} fill={(r.profit_unit ?? 0) >= 0 ? 'var(--profit)' : 'var(--loss)'} />
          ))}
        </Bar>
      </BarChart>
    </Frame>
  )
}

/** Simple multi-series line over days (e.g. material costs). Series capped at 3 (validated slots). */
export function MultiLine({ series, height }: { series: { name: string; points: { d: number; v: number | null }[] }[]; height?: number }) {
  const colors = ['var(--series-1)', 'var(--series-2)', 'var(--series-3)']
  const byDay = new Map<number, Row>()
  series.slice(0, 3).forEach((s, i) => s.points.forEach((p) => byDay.set(p.d, { ...(byDay.get(p.d) ?? { d: p.d }), [`s${i}`]: p.v })))
  const data = [...byDay.values()].sort((a, b) => (a.d as number) - (b.d as number))
  return (
    <Frame height={height}>
      <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="var(--grid)" vertical={false} />
        <XAxis dataKey="d" {...AXIS} tickFormatter={dayTick} minTickGap={30} />
        <YAxis {...AXIS} tickFormatter={formatCompactCopper} width={56} />
        <Tooltip content={<ChartTooltip money={['s0', 's1', 's2']} dateOnly />} />
        <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
        {series.slice(0, 3).map((s, i) => (
          <Line key={i} type="monotone" dataKey={`s${i}`} name={s.name} stroke={colors[i]} strokeWidth={2} dot={data.length < 3} connectNulls />
        ))}
      </LineChart>
    </Frame>
  )
}
