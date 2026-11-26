import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, ArrowRight, Bell, Boxes, CheckCircle2, Clock, Coins, LayoutDashboard, ScrollText, TrendingDown, TrendingUp } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Delta, EmptyState, ErrorState, ItemName, LiquidityBadge, Money, PageHeader, Pct, SalesCell, StatCard, TableSkeleton } from '@/components/common'
import { Tip } from '@/components/ui/overlays'
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, Progress, Select, Table, TBody, TD, TH, THead, TR } from '@/components/ui/primitives'
import { useStatus } from '@/hooks/queries'
import { api } from '@/lib/api'
import { formatDateTime, formatDuration, formatNumber, relativeTime } from '@/lib/format'
import type { Cooldown, Opportunity, Page } from '@/lib/types'

interface DashboardData {
  market_key: string
  snapshot: { t: number | null; item_count: number; listings: number | null }
  kpis: {
    items_monitored: number
    recipes_total: number
    recipes_profitable: number
    recipes_losing: number
    recipes_unpriced: number
    recipes_above_min_margin: number
    professions: number
    potential_daily_profit: number
    market_share_pct: number
    min_margin_pct: number
  }
  opportunities: Opportunity[]
  top_materials: { item_id: number; name: string; icon_url: string | null; quality: string | null; ask: number | null; median: number | null; vol24: number | null; sure24: number | null; value24: number | null; change24_pct: number | null }[]
  cooldowns: Cooldown[]
  checklist: { required: number; done: number }
  alerts: { id: number; item_id: number; name: string; condition: string; threshold: number; value: number | null }[]
}

const SORTS = [
  { v: 'balanced', l: 'Equilíbrio (lucro × volume × liquidez)' },
  { v: 'profit', l: 'Maior lucro unitário' },
  { v: 'margin', l: 'Maior margem' },
  { v: 'liquidity', l: 'Maior liquidez' },
]

export default function Dashboard() {
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ['dashboard'], queryFn: () => api.get<DashboardData>('/dashboard') })
  const { data: status } = useStatus()
  const [sort, setSort] = useState('balanced')
  const opp = useQuery({
    queryKey: ['opportunities', sort],
    queryFn: () => api.get<Page<Opportunity>>('/crafting/opportunities', { sort, page_size: 12, min_margin: data?.kpis.min_margin_pct }),
    enabled: !!data,
  })
  const navigate = useNavigate()

  if (error) return <ErrorState error={error} onRetry={refetch} />
  const k = data?.kpis
  const noSnapshot = data && !data.snapshot.t
  return (
    <div>
      <PageHeader
        icon={<LayoutDashboard />}
        title="Dashboard"
        description={data?.snapshot.t ? <>Mercado {data.market_key} · snapshot de {formatDateTime(data.snapshot.t)} ({relativeTime(data.snapshot.t)})</> : 'Visão geral do mercado e das oportunidades de crafting'}
      />

      {status?.last_error && status.snapshot.stale && (
        <div className="mb-4 flex items-start gap-3 rounded-lg border border-warn/30 bg-warn/5 px-4 py-3 text-sm">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warn" />
          <div>
            <p className="font-medium text-warn">Dados possivelmente desatualizados</p>
            <p className="text-text-2">
              Última falha de sincronização ({status.last_error.kind}): {status.last_error.message}. Os últimos dados válidos continuam disponíveis.
            </p>
          </div>
        </div>
      )}
      {noSnapshot && (
        <Card className="mb-4">
          <EmptyState title="Nenhum snapshot de mercado armazenado" description="A sincronização inicial ainda não concluiu ou a fonte está indisponível. Use o botão Atualizar no topo." />
        </Card>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
        <StatCard loading={isLoading} label="Itens monitorados" icon={<Boxes />} value={formatNumber(k?.items_monitored)} sub="no último snapshot" />
        <StatCard loading={isLoading} label="Receitas" icon={<ScrollText />} value={formatNumber(k?.recipes_total)} sub={`${k?.professions ?? 0} profissões`} />
        <StatCard loading={isLoading} label="Lucrativas" tone="profit" icon={<TrendingUp />} value={formatNumber(k?.recipes_profitable)} sub={`${k?.recipes_above_min_margin ?? 0} com margem ≥ ${k?.min_margin_pct ?? 0}%`} />
        <StatCard loading={isLoading} label="Com prejuízo" tone="loss" icon={<TrendingDown />} value={formatNumber(k?.recipes_losing)} sub={`${k?.recipes_unpriced ?? 0} sem preço completo`} />
        <StatCard
          loading={isLoading}
          label="Lucro potencial / dia"
          tone="gold"
          icon={<Coins />}
          value={<Money copper={k?.potential_daily_profit ?? 0} compact />}
          sub={
            <Tip content={`Soma do lucro diário estimado das 10 melhores oportunidades, assumindo vender ${k?.market_share_pct ?? 10}% do volume das últimas 24h (limitado por cooldowns). É uma estimativa, não uma previsão.`}>
              <span className="cursor-help underline decoration-dotted">estimativa · top 10</span>
            </Tip>
          }
        />
        <StatCard
          loading={isLoading}
          label="Checklist de hoje"
          icon={<CheckCircle2 />}
          value={`${data?.checklist.done ?? 0}/${data?.checklist.required ?? 0}`}
          sub={<Progress value={data?.checklist.required ? (data.checklist.done / data.checklist.required) * 100 : 0} className="mt-1" />}
        />
      </div>

      <div className="mt-4 grid gap-4 2xl:grid-cols-3">
        <Card className="2xl:col-span-2">
          <CardHeader>
            <div>
              <CardTitle>Melhores oportunidades</CardTitle>
              <CardDescription>Lucro unitário ≠ lucro diário: o potencial diário considera volume, sua fatia do mercado e cooldowns.</CardDescription>
            </div>
            <Select value={sort} onChange={(e) => setSort(e.target.value)} className="h-8 text-xs" aria-label="Ordenar oportunidades">
              {SORTS.map((s) => (
                <option key={s.v} value={s.v}>
                  {s.l}
                </option>
              ))}
            </Select>
          </CardHeader>
          {opp.isLoading || isLoading ? (
            <TableSkeleton rows={6} cols={6} />
          ) : !opp.data?.items.length ? (
            <EmptyState title="Nenhuma oportunidade lucrativa" description="Com os preços atuais e a margem mínima configurada, nenhuma receita completa dá lucro." />
          ) : (
            <Table>
              <THead>
                <TR className="hover:bg-transparent">
                  <TH>Produto</TH>
                  <TH className="text-right">Custo</TH>
                  <TH className="text-right">Venda</TH>
                  <TH className="text-right">Lucro un.</TH>
                  <TH className="text-right">Margem</TH>
                  <TH className="text-right">Vendas 24h</TH>
                  <TH>Disponível</TH>
                  <TH>Liquidez</TH>
                  <TH className="text-right">Potencial/dia</TH>
                </TR>
              </THead>
              <TBody>
                {opp.data.items.map((o) => (
                  <TR key={o.recipe_id} className="cursor-pointer" onClick={() => navigate(`/crafting?recipe=${o.recipe_id}`)}>
                    <TD className="max-w-[260px]">
                      <ItemName name={o.product?.name ?? o.name} quality={o.product?.quality} icon={o.product?.icon_url} sub={o.product && o.product.name !== o.name ? `${o.name} · ${o.profession}` : o.profession} />
                    </TD>
                    <TD className="text-right">
                      <Money copper={o.cost_unit} />
                    </TD>
                    <TD className="text-right">
                      <Money copper={o.sell_price_unit} />
                      {o.sell_channel === 'vendor' && <div className="text-[10px] text-muted">via NPC</div>}
                    </TD>
                    <TD className="text-right font-medium">
                      <Money copper={o.profit_unit} colorize signed />
                    </TD>
                    <TD className="text-right">
                      <Pct value={o.margin_pct} />
                    </TD>
                    <TD className="text-right">
                      <SalesCell vol={o.vol24} sure={o.sure24} commodity={o.is_commodity} />
                    </TD>
                    <TD className="num text-text-2">{formatNumber(o.listed)}</TD>
                    <TD>
                      <LiquidityBadge score={o.liquidity} label={o.liquidity_label} />
                    </TD>
                    <TD className="text-right">
                      <Tip content={`${formatNumber(o.daily_potential_units, 2)} un./dia × lucro unitário${o.max_daily_units ? ` (limitado pelo cooldown: ${o.max_daily_units}/dia)` : ''}`}>
                        <span>
                          <Money copper={o.daily_potential_profit} compact />
                        </span>
                      </Tip>
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
          <div className="flex justify-end border-t border-border px-4 py-2">
            <Link to="/professions" className="inline-flex items-center gap-1 text-xs text-gold hover:underline">
              Ver todas as receitas <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
        </Card>

        <div className="grid content-start gap-4 lg:grid-cols-2 2xl:grid-cols-1">
          <Card className="lg:row-span-2 2xl:row-span-1">
            <CardHeader>
              <div>
                <CardTitle>Materiais mais negociados</CardTitle>
                <CardDescription>Reagentes por valor negociado nas últimas 24h</CardDescription>
              </div>
            </CardHeader>
            <CardContent className="space-y-1 px-3">
              {isLoading && <TableSkeleton rows={5} cols={2} />}
              {data?.top_materials.map((m) => (
                <Link key={m.item_id} to={`/items/${m.item_id}`} className="flex items-center justify-between gap-2 rounded-md px-2 py-1.5 hover:bg-surface-2">
                  <ItemName name={m.name} quality={m.quality} icon={m.icon_url} size={24} sub={<SalesCell vol={m.vol24} sure={m.sure24} commodity />} />
                  <div className="text-right">
                    <Money copper={m.ask} className="text-sm" />
                    <div>
                      <Delta pct={m.change24_pct} />
                    </div>
                  </div>
                </Link>
              ))}
              {data && !data.top_materials.length && <p className="px-2 text-sm text-muted">Sem dados de mercado.</p>}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Clock className="h-4 w-4 text-muted" /> Cooldowns
              </CardTitle>
              <Link to="/farm?tab=cooldowns" className="text-xs text-gold hover:underline">
                Gerenciar
              </Link>
            </CardHeader>
            <CardContent className="space-y-2">
              {data?.cooldowns.length === 0 && <p className="text-sm text-muted">Nenhum cooldown cadastrado.</p>}
              {data?.cooldowns.map((c) => (
                <div key={c.id} className="flex items-center justify-between text-sm">
                  <span className="truncate text-text-2">{c.name}</span>
                  {c.ready ? <Badge variant="profit">Disponível</Badge> : <Badge variant="outline">{formatDuration(c.remaining_seconds)}</Badge>}
                </div>
              ))}
            </CardContent>
          </Card>

          {!!data?.alerts.length && (
            <Card className="border-warn/30">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-warn">
                  <Bell className="h-4 w-4" /> Alertas disparados
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {data.alerts.map((a) => (
                  <Link to={`/items/${a.item_id}`} key={a.id} className="flex items-center justify-between text-sm hover:text-gold">
                    <span>{a.name}</span>
                    <span className="text-xs text-text-2">
                      {a.condition === 'below' ? '≤' : '≥'} <Money copper={a.threshold} /> · agora <Money copper={a.value} />
                    </span>
                  </Link>
                ))}
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  )
}
