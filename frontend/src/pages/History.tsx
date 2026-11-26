import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { History as HistoryIcon, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { CandleChart, CostPriceChart, ListedChart, MultiLine, PriceChart, ProfitBars, VolumeChart } from '@/components/charts/Charts'
import { EmptyState, ItemName, ItemSearch, Money, PageHeader, useDebounced } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/overlays'
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, Input, Select, Skeleton, Table, TBody, TD, TH, THead, TR } from '@/components/ui/primitives'
import { api } from '@/lib/api'
import { formatDate, formatNumber } from '@/lib/format'
import type { Page, RecipeRow } from '@/lib/types'

const PERIODS = [
  { h: 24, l: '24 horas' },
  { h: 72, l: '3 dias' },
  { h: 168, l: '7 dias' },
  { h: 336, l: '14 dias' },
  { h: 720, l: '30 dias' },
]

function ItemHistory({ itemId, setItemId }: { itemId: number | null; setItemId: (id: number | null) => void }) {
  const [hours, setHours] = useState(168)
  const item = useQuery({ queryKey: ['item', itemId], queryFn: () => api.get<{ item: { id: number; name: string; icon_url: string | null; quality: string | null } }>(`/market/items/${itemId}`), enabled: !!itemId })
  const h = useQuery({
    queryKey: ['item-history', itemId, hours],
    queryFn: () => api.get<{ source: string; stale: boolean; hourly: Record<string, number | null>[]; daily: Record<string, number | null>[] }>(`/market/items/${itemId}/history`, { hours }),
    enabled: !!itemId,
  })
  const local = useQuery({ queryKey: ['item-local', itemId], queryFn: () => api.get<{ local_daily: Record<string, number | null>[]; local_hourly: Record<string, number | null>[] }>(`/market/items/${itemId}/local-history`, { days: 90 }), enabled: !!itemId })
  const hourly = useMemo(() => (h.data?.hourly ?? []).map((r) => ({ ...r, confirmed: r.sure, estimated: r.sold !== null && r.sold !== undefined ? r.sold - (r.sure ?? 0) : null })), [h.data])
  const daily = useMemo(() => (h.data?.daily ?? []).map((r) => ({ d: r.d as number, low: r.low, high: r.high, close: r.close, confirmed: r.sure, estimated: r.vol !== null && r.vol !== undefined ? r.vol - (r.sure ?? 0) : null })), [h.data])
  return (
    <div className="grid gap-4">
      <Card className="flex flex-wrap items-center gap-3 p-3">
        {itemId && item.data ? (
          <div className="flex items-center gap-2 rounded-md border border-border bg-surface-2 px-3 py-1.5">
            <ItemName name={item.data.item.name} quality={item.data.item.quality} icon={item.data.item.icon_url} size={22} />
            <Button variant="ghost" size="icon-sm" onClick={() => setItemId(null)} aria-label="Trocar item">
              <X />
            </Button>
          </div>
        ) : (
          <ItemSearch onSelect={(it) => setItemId(it.id)} className="w-80" />
        )}
        <Select value={hours} onChange={(e) => setHours(Number(e.target.value))} aria-label="Período">
          {PERIODS.map((p) => (
            <option key={p.h} value={p.h}>
              {p.l}
            </option>
          ))}
        </Select>
        {h.data && (
          <span className="text-xs text-muted">
            Fonte: {h.data.source}
            {h.data.stale && ' (desatualizado)'}
          </span>
        )}
      </Card>
      {!itemId ? (
        <Card>
          <EmptyState icon={<HistoryIcon />} title="Escolha um item" description="Históricos são consultados individualmente na API e guardados em cache local por snapshot." />
        </Card>
      ) : h.isLoading ? (
        <Skeleton className="h-72" />
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Preço por hora</CardTitle>
            </CardHeader>
            <CardContent>{hourly.length ? <PriceChart data={hourly} /> : <EmptyState title="Sem dados" />}</CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Preço por dia</CardTitle>
            </CardHeader>
            <CardContent>{daily.length ? <CandleChart data={daily as { d: number; low: number | null; high: number | null; close: number | null }[]} /> : <EmptyState title="Sem dados" />}</CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Volume por dia</CardTitle>
              <CardDescription>Confirmadas vs. estimadas</CardDescription>
            </CardHeader>
            <CardContent>{daily.length ? <VolumeChart data={daily} xKey="d" daily /> : <EmptyState title="Sem dados" />}</CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Quantidade disponível</CardTitle>
            </CardHeader>
            <CardContent>{hourly.length ? <ListedChart data={hourly} /> : <EmptyState title="Sem dados" />}</CardContent>
          </Card>
          <Card className="xl:col-span-2">
            <CardHeader>
              <div>
                <CardTitle>Histórico local (snapshots armazenados)</CardTitle>
                <CardDescription>Rollup diário observado por esta instalação — disponível offline e mantido permanentemente</CardDescription>
              </div>
            </CardHeader>
            {local.data?.local_daily.length ? (
              <Table>
                <THead>
                  <TR className="hover:bg-transparent">
                    <TH>Dia</TH>
                    <TH className="text-right">Abertura</TH>
                    <TH className="text-right">Mín.</TH>
                    <TH className="text-right">Máx.</TH>
                    <TH className="text-right">Fechamento</TH>
                    <TH className="text-right">Disponível</TH>
                    <TH className="text-right">Vendas 24h</TH>
                    <TH className="text-right">Amostras</TH>
                  </TR>
                </THead>
                <TBody>
                  {local.data.local_daily
                    .slice()
                    .reverse()
                    .map((r) => (
                      <TR key={r.d}>
                        <TD>{formatDate(r.d)}</TD>
                        {(['open', 'low', 'high', 'close'] as const).map((k) => (
                          <TD key={k} className="num text-right">
                            {r[k] === null ? '—' : <MoneyCell v={r[k]} />}
                          </TD>
                        ))}
                        <TD className="num text-right">{formatNumber(r.listed)}</TD>
                        <TD className="num text-right">{formatNumber(r.vol)}</TD>
                        <TD className="num text-right text-muted">{r.samples}</TD>
                      </TR>
                    ))}
                </TBody>
              </Table>
            ) : (
              <EmptyState title="Ainda sem histórico local para este item" />
            )}
          </Card>
        </div>
      )}
    </div>
  )
}

function MoneyCell({ v }: { v: number | null | undefined }) {
  return <Money copper={v} />
}

function RecipeHistory({ recipeId, setRecipeId }: { recipeId: number | null; setRecipeId: (id: number | null) => void }) {
  const [search, setSearch] = useState('')
  const debounced = useDebounced(search)
  const [days, setDays] = useState(30)
  const found = useQuery({ queryKey: ['hist-recipe-search', debounced], queryFn: () => api.get<Page<RecipeRow>>('/recipes', { search: debounced, page_size: 8 }), enabled: debounced.length >= 2 })
  const q = useQuery({
    queryKey: ['recipe-history', recipeId, days],
    queryFn: () => api.get<{ recipe: { name: string }; hourly: Record<string, number | null>[]; daily: Record<string, number | null>[]; note: string; pricing: { buy_strategy: string; sell_strategy: string; fee_pct: number } }>(`/history/recipes/${recipeId}`, { days }),
    enabled: !!recipeId,
    placeholderData: keepPreviousData,
  })
  return (
    <div className="grid gap-4">
      <Card className="flex flex-wrap items-center gap-3 p-3">
        {recipeId && q.data ? (
          <Badge variant="gold" className="gap-2 py-1 text-xs">
            {q.data.recipe.name}
            <button className="cursor-pointer" onClick={() => setRecipeId(null)} aria-label="Trocar receita">
              ×
            </button>
          </Badge>
        ) : (
          <div className="relative w-80">
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Buscar receita…" />
            {!!found.data?.items.length && (
              <div className="absolute z-20 mt-1 w-full rounded-md border border-border-strong bg-surface p-1 shadow-xl">
                {found.data.items.map((r) => (
                  <button key={r.id} className="w-full cursor-pointer rounded px-2 py-1 text-left text-sm hover:bg-surface-3" onClick={() => { setRecipeId(r.id); setSearch('') }}>
                    {r.name} <span className="text-xs text-muted">· {r.profession.name}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        <Select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Dias">
          <option value={7}>7 dias</option>
          <option value={30}>30 dias</option>
          <option value={90}>90 dias</option>
          <option value={365}>1 ano</option>
        </Select>
      </Card>
      {!recipeId ? (
        <Card>
          <EmptyState title="Escolha uma receita" description="Evolução da rentabilidade com base nos snapshots armazenados localmente." />
        </Card>
      ) : !q.data ? (
        <Skeleton className="h-72" />
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Custo × preço por snapshot</CardTitle>
                <CardDescription>{q.data.note}</CardDescription>
              </div>
            </CardHeader>
            <CardContent>{q.data.hourly.length >= 1 ? <CostPriceChart data={q.data.hourly} xKey="t" /> : <EmptyState title="Sem snapshots locais" />}</CardContent>
          </Card>
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Lucro unitário por snapshot</CardTitle>
                <CardDescription>Verde = lucro · vermelho = prejuízo</CardDescription>
              </div>
            </CardHeader>
            <CardContent>{q.data.hourly.length ? <ProfitBars data={q.data.hourly} xKey="t" /> : <EmptyState title="Sem dados" />}</CardContent>
          </Card>
          <Card className="xl:col-span-2">
            <CardHeader>
              <div>
                <CardTitle>Rentabilidade diária</CardTitle>
                <CardDescription>Valor calculado e guardado a cada dia (permanente)</CardDescription>
              </div>
            </CardHeader>
            <CardContent>{q.data.daily.length ? <CostPriceChart data={q.data.daily} xKey="d" daily /> : <EmptyState title="Ainda sem histórico diário" description="O histórico diário cresce a cada snapshot ingerido." />}</CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}

function MaterialsHistory() {
  const [items, setItems] = useState<{ id: number; name: string }[]>([])
  const [days, setDays] = useState(30)
  const q = useQuery({
    queryKey: ['materials-history', items.map((i) => i.id).join(','), days],
    queryFn: () => api.get<{ series: { item_id: number; name: string; points: { d: number; close: number | null }[] }[] }>('/history/materials', { item_ids: items.map((i) => i.id).join(','), days }),
    enabled: items.length > 0,
  })
  return (
    <div className="grid gap-4">
      <Card className="flex flex-wrap items-center gap-3 p-3">
        {items.map((i) => (
          <Badge key={i.id} className="gap-2 py-1">
            {i.name}
            <button className="cursor-pointer" onClick={() => setItems((s) => s.filter((x) => x.id !== i.id))} aria-label={`Remover ${i.name}`}>
              ×
            </button>
          </Badge>
        ))}
        {items.length < 3 && <ItemSearch onSelect={(it) => setItems((s) => (s.some((x) => x.id === it.id) ? s : [...s, { id: it.id, name: it.name }]))} className="w-72" placeholder="Adicionar material (até 3)…" />}
        <Select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Dias">
          <option value={7}>7 dias</option>
          <option value={30}>30 dias</option>
          <option value={90}>90 dias</option>
        </Select>
      </Card>
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Evolução do custo dos materiais</CardTitle>
            <CardDescription>Fechamento diário do menor preço (snapshots locais)</CardDescription>
          </div>
        </CardHeader>
        <CardContent>
          {!items.length ? (
            <EmptyState title="Selecione até 3 materiais" />
          ) : q.data?.series.some((s) => s.points.length) ? (
            <MultiLine series={q.data.series.map((s) => ({ name: s.name, points: s.points.map((p) => ({ d: p.d, v: p.close })) }))} />
          ) : (
            <EmptyState title="Sem histórico local ainda" />
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function Overview() {
  const [days, setDays] = useState(30)
  const q = useQuery({ queryKey: ['history-overview', days], queryFn: () => api.get<{ profitability: { d: number; profitable: number; losing: number; avg_margin_pct: number | null }[]; snapshots: { t: number; listings: number | null; sold: number | null; traded: number | null; items: number }[] }>('/history/overview', { days }) })
  return (
    <div className="grid gap-4">
      <div className="flex justify-end">
        <Select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Dias">
          <option value={7}>7 dias</option>
          <option value={30}>30 dias</option>
          <option value={90}>90 dias</option>
        </Select>
      </div>
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Receitas lucrativas por dia</CardTitle>
            <CardDescription>Contagem diária a partir dos cálculos armazenados</CardDescription>
          </div>
        </CardHeader>
        {q.data?.profitability.length ? (
          <Table>
            <THead>
              <TR className="hover:bg-transparent">
                <TH>Dia</TH>
                <TH className="text-right">Lucrativas</TH>
                <TH className="text-right">Com prejuízo</TH>
                <TH className="text-right">Margem média (lucrativas)</TH>
              </TR>
            </THead>
            <TBody>
              {q.data.profitability
                .slice()
                .reverse()
                .map((r) => (
                  <TR key={r.d}>
                    <TD>{formatDate(r.d)}</TD>
                    <TD className="num text-right text-profit">{r.profitable}</TD>
                    <TD className="num text-right text-loss">{r.losing}</TD>
                    <TD className="num text-right">{r.avg_margin_pct === null ? '—' : `${r.avg_margin_pct.toLocaleString('pt-BR')}%`}</TD>
                  </TR>
                ))}
            </TBody>
          </Table>
        ) : (
          <EmptyState title="Sem dados ainda" />
        )}
      </Card>
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Snapshots armazenados</CardTitle>
            <CardDescription>Snapshots completos ficam guardados pelo período de retenção configurado</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="text-sm text-text-2">{q.data ? `${q.data.snapshots.length} snapshots no período.` : '…'}</CardContent>
      </Card>
    </div>
  )
}

export default function HistoryPage() {
  const [params, setParams] = useSearchParams()
  const recipeId = params.get('recipe') ? Number(params.get('recipe')) : null
  const itemId = params.get('item') ? Number(params.get('item')) : null
  const tab = params.get('tab') ?? (recipeId ? 'recipe' : 'item')
  const update = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    Object.entries(patch).forEach(([k, v]) => (v === null ? next.delete(k) : next.set(k, v)))
    setParams(next, { replace: true })
  }
  return (
    <div>
      <PageHeader icon={<HistoryIcon />} title="History" description="Preços, volume, disponibilidade, rentabilidade e custo dos materiais ao longo do tempo" />
      <Tabs value={tab} onValueChange={(t) => update({ tab: t })}>
        <TabsList>
          <TabsTrigger value="item">Item</TabsTrigger>
          <TabsTrigger value="recipe">Rentabilidade</TabsTrigger>
          <TabsTrigger value="materials">Custo de materiais</TabsTrigger>
          <TabsTrigger value="overview">Visão geral</TabsTrigger>
        </TabsList>
        <TabsContent value="item">
          <ItemHistory itemId={itemId} setItemId={(id) => update({ item: id ? String(id) : null })} />
        </TabsContent>
        <TabsContent value="recipe">
          <RecipeHistory recipeId={recipeId} setRecipeId={(id) => update({ recipe: id ? String(id) : null })} />
        </TabsContent>
        <TabsContent value="materials">
          <MaterialsHistory />
        </TabsContent>
        <TabsContent value="overview">
          <Overview />
        </TabsContent>
      </Tabs>
    </div>
  )
}
