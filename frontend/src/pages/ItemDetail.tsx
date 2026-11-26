import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Bell, Info, ShoppingCart, Star } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { toast } from 'sonner'
import { CandleChart, ListedChart, PriceChart, VolumeChart } from '@/components/charts/Charts'
import { Delta, EmptyState, ErrorState, ItemIcon, LastSold, LiquidityBadge, Money, MoneyInput, Pct, SalesCell, TableSkeleton } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogFooter, Tabs, TabsContent, TabsList, TabsTrigger, Tip } from '@/components/ui/overlays'
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, Select, Skeleton, Table, TBody, TD, TH, THead, TR } from '@/components/ui/primitives'
import { useFavoriteToggle } from '@/hooks/queries'
import { api, errorMessage } from '@/lib/api'
import { formatDate, formatDateTime, formatNumber, relativeTime } from '@/lib/format'
import type { ItemBase, ItemStats } from '@/lib/types'
import { cn } from '@/lib/utils'

interface Detail {
  item: ItemBase
  market_key: string
  snapshot_t: number | null
  listed_now: boolean
  stats: ItemStats | null
  favorite: boolean
  inventory_qty: number
  material: { manual_price_copper: number | null; reference_price_copper: number | null; reference_price_label: string | null; origin: string | null; notes: string | null } | null
  used_in: { recipe_id: number; name: string; profession: string; quantity: number; profit_unit: number | null }[]
  made_by: { recipe_id: number; name: string; profession: string; cost_unit: number | null; profit_unit: number | null }[]
}

interface HistoryData {
  source: 'api' | 'cache' | 'local' | 'none'
  stale: boolean
  error?: string
  message?: string
  fetched_at?: string
  hourly: Record<string, number | null>[]
  daily: Record<string, number | null>[]
  trades: { t: number; price: number; units: number; sure: number | null }[]
  book: { price: number; units: number; auctions: number | null }[]
  book_more: number | null
  book_t: number | null
  method: { v: number; since: number } | null
  local_hourly?: Record<string, number | null>[]
  local_daily?: Record<string, number | null>[]
}

interface CompareData {
  markets: { key: string; region: string; grp: number; group_name: string; group_confirmed: boolean; faction_name: string; snapshot_t: number | null; stats: Record<string, number | null> | null }[]
}

const PERIODS = [
  { h: 24, l: '24h' },
  { h: 72, l: '3 dias' },
  { h: 168, l: '7 dias' },
  { h: 336, l: '14 dias' },
  { h: 720, l: '30 dias' },
]

function Stat({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <div className="rounded-md border border-border bg-surface-2 px-3 py-2.5">
      <div className="flex items-center gap-1 text-[11px] uppercase tracking-wider text-muted">
        {label}
        {hint && (
          <Tip content={hint}>
            <Info className="h-3 w-3 cursor-help" />
          </Tip>
        )}
      </div>
      <div className="mt-1 text-sm font-medium">{children}</div>
    </div>
  )
}

function AlertDialog({ itemId, open, onOpenChange, current }: { itemId: number; open: boolean; onOpenChange: (o: boolean) => void; current: number | null }) {
  const [condition, setCondition] = useState<'below' | 'above'>('below')
  const [field, setField] = useState<'ask' | 'median'>('ask')
  const [threshold, setThreshold] = useState<number | null>(current)
  const qc = useQueryClient()
  const m = useMutation({
    mutationFn: () => api.post('/alerts', { item_id: itemId, condition, price_field: field, threshold_copper: threshold }),
    onSuccess: () => {
      toast.success('Alerta criado — será avaliado a cada novo snapshot')
      qc.invalidateQueries({ queryKey: ['alerts'] })
      onOpenChange(false)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Novo alerta de preço" description="Você recebe uma notificação na interface quando a condição for atingida.">
        <div className="grid gap-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Condição">
              <Select value={condition} onChange={(e) => setCondition(e.target.value as 'below' | 'above')}>
                <option value="below">Preço abaixo de</option>
                <option value="above">Preço acima de</option>
              </Select>
            </Field>
            <Field label="Preço observado">
              <Select value={field} onChange={(e) => setField(e.target.value as 'ask' | 'median')}>
                <option value="ask">Menor preço</option>
                <option value="median">Mediana</option>
              </Select>
            </Field>
          </div>
          <Field label="Limite">
            <MoneyInput value={threshold} onChange={setThreshold} />
          </Field>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancelar
          </Button>
          <Button disabled={threshold === null || m.isPending} onClick={() => m.mutate()}>
            Criar alerta
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function AddToListDialog({ itemId, open, onOpenChange }: { itemId: number; open: boolean; onOpenChange: (o: boolean) => void }) {
  const lists = useQuery({ queryKey: ['shopping-lists'], queryFn: () => api.get<{ lists: { id: number; name: string }[] }>('/shopping-lists'), enabled: open })
  const [listId, setListId] = useState('')
  const [qty, setQty] = useState('1')
  const [newName, setNewName] = useState('')
  const qc = useQueryClient()
  const m = useMutation({
    mutationFn: async () => {
      let id = listId
      if (!id) {
        const created = await api.post<{ id: number }>('/shopping-lists', { name: newName || 'Compras' })
        id = String(created.id)
      }
      return api.post(`/shopping-lists/${id}/items`, { item_id: itemId, quantity: Number(qty) })
    },
    onSuccess: () => {
      toast.success('Adicionado à lista de compras')
      qc.invalidateQueries({ queryKey: ['shopping-lists'] })
      onOpenChange(false)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Adicionar à lista de compras">
        <div className="grid gap-3">
          <Field label="Lista">
            <Select value={listId} onChange={(e) => setListId(e.target.value)}>
              <option value="">+ Nova lista</option>
              {lists.data?.lists.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </Select>
          </Field>
          {!listId && (
            <Field label="Nome da nova lista">
              <Input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Compras" />
            </Field>
          )}
          <Field label="Quantidade">
            <Input value={qty} onChange={(e) => setQty(e.target.value.replace(/\D/g, ''))} inputMode="numeric" />
          </Field>
        </div>
        <DialogFooter>
          <Button disabled={!Number(qty) || m.isPending} onClick={() => m.mutate()}>
            Adicionar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

export default function ItemDetail() {
  const { itemId } = useParams()
  const id = Number(itemId)
  const navigate = useNavigate()
  const [hours, setHours] = useState(168)
  const [alertOpen, setAlertOpen] = useState(false)
  const [listOpen, setListOpen] = useState(false)
  const fav = useFavoriteToggle()
  const detail = useQuery({ queryKey: ['item', id], queryFn: () => api.get<Detail>(`/market/items/${id}`), enabled: Number.isFinite(id) })
  const hist = useQuery({ queryKey: ['item-history', id, hours], queryFn: () => api.get<HistoryData>(`/market/items/${id}/history`, { hours }), enabled: Number.isFinite(id) })
  const [tab, setTab] = useState('price')
  const compare = useQuery({ queryKey: ['item-compare', id], queryFn: () => api.get<CompareData>(`/market/items/${id}/compare`), enabled: tab === 'compare' })

  const hourly = useMemo(() => {
    const h = hist.data
    if (!h) return []
    if (h.source === 'local' && h.local_hourly) {
      return h.local_hourly.map((r) => ({ t: r.t, ask: r.ask, median: r.median, listed: r.listed, confirmed: null, estimated: null }))
    }
    return h.hourly.map((r) => ({
      t: r.t,
      ask: r.ask,
      median: r.median,
      listed: r.listed,
      confirmed: r.sure,
      estimated: r.sold !== null && r.sold !== undefined ? r.sold - (r.sure ?? 0) : null,
    }))
  }, [hist.data])
  const daily = useMemo(
    () =>
      (hist.data?.daily ?? []).map((r) => ({
        d: r.d as number,
        low: r.low ?? null,
        high: r.high ?? null,
        close: r.close ?? null,
        listed: r.listed,
        confirmed: r.sure,
        estimated: r.vol !== null && r.vol !== undefined ? r.vol - (r.sure ?? 0) : null,
      })),
    [hist.data],
  )

  if (detail.error) return <ErrorState error={detail.error} onRetry={detail.refetch} />
  const d = detail.data
  const st = d?.stats
  const commodity = st?.is_commodity
  return (
    <div>
      <button onClick={() => navigate(-1)} className="mb-3 inline-flex cursor-pointer items-center gap-1 text-xs text-muted hover:text-text">
        <ArrowLeft className="h-3.5 w-3.5" /> Voltar
      </button>
      {!d ? (
        <Skeleton className="h-16 w-96" />
      ) : (
        <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <ItemIcon url={d.item.icon_url} quality={d.item.quality} size={52} />
            <div>
              <h1 className={cn('text-xl font-semibold', d.item.quality && `q-${d.item.quality}`)}>{d.item.name}</h1>
              <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
                <span className="num">#{d.item.id}</span>
                {d.item.item_class && (
                  <span>
                    {d.item.item_class} / {d.item.item_subclass}
                  </span>
                )}
                {d.item.level ? <span>Nível {d.item.level}</span> : null}
                {st && (commodity ? <Badge variant="info">Commodity</Badge> : <Badge variant="warn">Não-commodity · vendas estimadas</Badge>)}
                {!d.listed_now && <Badge variant="outline">Não anunciado no snapshot atual</Badge>}
                {d.inventory_qty > 0 && <Badge variant="gold">{formatNumber(d.inventory_qty)} no inventário</Badge>}
              </div>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => fav.mutate({ itemId: id, favorite: d.favorite })}>
              <Star className={cn(d.favorite && 'fill-gold text-gold')} /> {d.favorite ? 'Favorito' : 'Favoritar'}
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setListOpen(true)}>
              <ShoppingCart /> Lista de compras
            </Button>
            <Button variant="secondary" size="sm" onClick={() => setAlertOpen(true)}>
              <Bell /> Alerta
            </Button>
          </div>
        </div>
      )}

      {st ? (
        <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
          <Stat label="Menor preço">
            <Money copper={st.ask} />
            <div>
              <Delta pct={st.change24_pct} />
            </div>
          </Stat>
          <Stat label="Próximo nível" hint="ask2: próximo nível de preço acima do menor">
            <Money copper={st.ask2} />
          </Stat>
          <Stat label="Mediana" hint="Mediana dos preços anunciados, ponderada pela quantidade">
            <Money copper={st.median} />
          </Stat>
          <Stat label="Disponível">
            <span className="num">{formatNumber(st.listed)}</span> <span className="text-xs text-muted">em {formatNumber(st.listings)} anúncios</span>
          </Stat>
          <Stat label="Profundidade 5%" hint="Unidades anunciadas até 5% acima do menor preço">
            <span className="num">{formatNumber(st.depth5)}</span>
          </Stat>
          <Stat label="Vendas 24h" hint="Volume inferido: confirmadas (✓) + estimadas. É um piso, não uma contagem exata.">
            <SalesCell vol={st.vol24} sure={st.sure24} commodity={commodity} />
          </Stat>
          <Stat label="Valor 24h" hint="Cobre pago nas vendas inferidas das últimas 24h">
            <Money copper={st.value24} compact />
          </Stat>
          <Stat label="Última venda">
            <LastSold t={st.last_sold_t} price={st.last_sold_p} />
          </Stat>
        </div>
      ) : d && !d.listed_now ? (
        <Card className="mb-4 px-4 py-3 text-sm text-muted">Este item não está anunciado no snapshot atual do mercado {d.market_key}.</Card>
      ) : null}

      {st && (
        <div className="mb-4 flex flex-wrap gap-x-6 gap-y-1 text-xs text-muted">
          <span>
            Adicionadas 24h: <b className="num text-text-2">{formatNumber(st.added24)}</b>
          </span>
          <span>
            Canceladas: <b className="num text-text-2">{formatNumber(st.cancelled24)}</b>
          </span>
          <span>
            Expiradas: <b className="num text-text-2">{formatNumber(st.expired24)}</b>
          </span>
          <span>
            Faixa 24h: <Money copper={st.lo24} /> – <Money copper={st.hi24} />
          </span>
          <span>
            Horas com dados de fluxo: <b className="num text-text-2">{st.flow_hours ?? '—'}/24</b>
          </span>
          <span className="flex items-center gap-1">
            Liquidez: <LiquidityBadge score={st.liquidity} label={st.liquidity_label} />
          </span>
        </div>
      )}

      <Tabs value={tab} onValueChange={setTab}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <TabsList>
            <TabsTrigger value="price">Preço</TabsTrigger>
            <TabsTrigger value="volume">Volume</TabsTrigger>
            <TabsTrigger value="book">Order book</TabsTrigger>
            <TabsTrigger value="trades">Transações</TabsTrigger>
            <TabsTrigger value="compare">Outros mercados</TabsTrigger>
            <TabsTrigger value="recipes">Receitas ({(d?.used_in.length ?? 0) + (d?.made_by.length ?? 0)})</TabsTrigger>
          </TabsList>
          <div className="flex items-center gap-2">
            {hist.data && (
              <span className="text-[11px] text-muted">
                Fonte: {hist.data.source === 'api' ? 'API' : hist.data.source === 'cache' ? 'cache local' : hist.data.source === 'local' ? 'snapshots locais' : '—'}
                {hist.data.stale && <span className="ml-1 text-warn">(desatualizado{hist.data.error ? ' — fonte indisponível' : ''})</span>}
              </span>
            )}
            <Select value={hours} onChange={(e) => setHours(Number(e.target.value))} className="h-8 text-xs" aria-label="Período">
              {PERIODS.map((p) => (
                <option key={p.h} value={p.h}>
                  {p.l}
                </option>
              ))}
            </Select>
          </div>
        </div>

        <TabsContent value="price" className="grid gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Preço por hora</CardTitle>
                <CardDescription>Menor preço anunciado e mediana</CardDescription>
              </div>
            </CardHeader>
            <CardContent>{hist.isLoading ? <Skeleton className="h-60" /> : hourly.length ? <PriceChart data={hourly} /> : <EmptyState title="Sem histórico horário" description={hist.data?.message} />}</CardContent>
          </Card>
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Preço por dia</CardTitle>
                <CardDescription>Candles diários (UTC): faixa mín–máx e fechamento · histórico permanente</CardDescription>
              </div>
            </CardHeader>
            <CardContent>{hist.isLoading ? <Skeleton className="h-60" /> : daily.length ? <CandleChart data={daily} /> : <EmptyState title="Sem candles diários" />}</CardContent>
          </Card>
          <Card className="xl:col-span-2">
            <CardHeader>
              <div>
                <CardTitle>Quantidade anunciada</CardTitle>
                <CardDescription>Unidades disponíveis no AH ao longo do período</CardDescription>
              </div>
            </CardHeader>
            <CardContent>{hourly.length ? <ListedChart data={hourly} /> : <EmptyState title="Sem dados" />}</CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="volume" className="grid gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Vendas por hora</CardTitle>
                <CardDescription>{commodity === false ? 'Não-commodity: todas as vendas são estimadas.' : 'Confirmadas (compras parciais comprovadas) vs. estimadas.'}</CardDescription>
              </div>
            </CardHeader>
            <CardContent>{hourly.some((r) => r.estimated !== null) ? <VolumeChart data={hourly} /> : <EmptyState title="Sem dados de volume" description="Volume indisponível para este período/fonte." />}</CardContent>
          </Card>
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Vendas por dia</CardTitle>
                <CardDescription>Volume diário inferido{hist.data?.method ? ` · regras v${hist.data.method.v} desde ${formatDate(hist.data.method.since)}` : ''}</CardDescription>
              </div>
            </CardHeader>
            <CardContent>{daily.length ? <VolumeChart data={daily} xKey="d" daily /> : <EmptyState title="Sem dados" />}</CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="book">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Order book atual</CardTitle>
                <CardDescription>{hist.data?.book_t ? `Snapshot de ${formatDateTime(hist.data.book_t)}` : ''} {hist.data?.book_more ? `· +${hist.data.book_more} níveis não exibidos` : ''}</CardDescription>
              </div>
            </CardHeader>
            {hist.isLoading ? (
              <TableSkeleton rows={6} cols={4} />
            ) : !hist.data?.book.length ? (
              <EmptyState title="Order book indisponível" />
            ) : (
              <Table>
                <THead>
                  <TR className="hover:bg-transparent">
                    <TH>Preço unitário</TH>
                    <TH className="text-right">Unidades</TH>
                    <TH className="text-right">Anúncios</TH>
                    <TH className="text-right">Acumulado</TH>
                  </TR>
                </THead>
                <TBody>
                  {hist.data.book.reduce<{ rows: React.ReactNode[]; acc: number }>(
                    (s, b, i) => {
                      s.acc += b.units ?? 0
                      s.rows.push(
                        <TR key={i}>
                          <TD>
                            <Money copper={b.price} />
                          </TD>
                          <TD className="num text-right">{formatNumber(b.units)}</TD>
                          <TD className="num text-right text-text-2">{formatNumber(b.auctions)}</TD>
                          <TD className="num text-right text-muted">{formatNumber(s.acc)}</TD>
                        </TR>,
                      )
                      return s
                    },
                    { rows: [], acc: 0 },
                  ).rows}
                </TBody>
              </Table>
            )}
          </Card>
        </TabsContent>

        <TabsContent value="trades">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Transações inferidas</CardTitle>
                <CardDescription>Inferidas a partir de snapshots horários. "Confirmadas" é a parte comprovada; o resto é estimativa.</CardDescription>
              </div>
            </CardHeader>
            {!hist.data?.trades.length ? (
              <EmptyState title="Nenhuma transação no período" />
            ) : (
              <Table>
                <THead>
                  <TR className="hover:bg-transparent">
                    <TH>Snapshot</TH>
                    <TH>Preço unitário</TH>
                    <TH className="text-right">Unidades</TH>
                    <TH className="text-right">Confirmadas</TH>
                    <TH className="text-right">Estimadas</TH>
                  </TR>
                </THead>
                <TBody>
                  {hist.data.trades.slice(0, 100).map((t, i) => (
                    <TR key={i}>
                      <TD className="text-xs text-text-2">
                        {formatDateTime(t.t)} <span className="text-muted">({relativeTime(t.t)})</span>
                      </TD>
                      <TD>
                        <Money copper={t.price} />
                      </TD>
                      <TD className="num text-right">{formatNumber(t.units)}</TD>
                      <TD className="num text-right text-profit">{t.sure === null ? <span className="text-muted">—</span> : formatNumber(t.sure)}</TD>
                      <TD className="num text-right text-text-2">{t.sure === null ? formatNumber(t.units) : formatNumber(t.units - t.sure)}</TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )}
          </Card>
        </TabsContent>

        <TabsContent value="compare">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>O mesmo item em todos os mercados</CardTitle>
                <CardDescription>* rótulo de ruleset inferido pela comunidade, não confirmado pela Blizzard</CardDescription>
              </div>
            </CardHeader>
            {compare.isLoading ? (
              <TableSkeleton rows={8} cols={6} />
            ) : compare.error ? (
              <ErrorState error={compare.error} onRetry={compare.refetch} />
            ) : (
              <Table>
                <THead>
                  <TR className="hover:bg-transparent">
                    <TH>Mercado</TH>
                    <TH className="text-right">Menor preço</TH>
                    <TH className="text-right">Mediana</TH>
                    <TH className="text-right">Disponível</TH>
                    <TH className="text-right">Vendas 24h</TH>
                    <TH className="text-right">vs. atual</TH>
                  </TR>
                </THead>
                <TBody>
                  {compare.data?.markets
                    .filter((m) => m.stats)
                    .sort((a, b) => (a.stats?.ask ?? Infinity) - (b.stats?.ask ?? Infinity))
                    .map((m) => {
                      const current = m.key === d?.market_key
                      const diff = st?.ask && m.stats?.ask ? ((m.stats.ask - st.ask) / st.ask) * 100 : null
                      return (
                        <TR key={m.key} className={cn(current && 'bg-gold-soft')}>
                          <TD>
                            <span className="font-medium">
                              {m.region.toUpperCase()} · {m.group_name}
                              {!m.group_confirmed && '*'} · {m.faction_name}
                            </span>
                            <span className="num ml-2 text-xs text-muted">{m.key}</span>
                            {current && <Badge variant="gold" className="ml-2">atual</Badge>}
                          </TD>
                          <TD className="text-right">
                            <Money copper={m.stats?.ask} />
                          </TD>
                          <TD className="text-right">
                            <Money copper={m.stats?.median} />
                          </TD>
                          <TD className="num text-right">{formatNumber(m.stats?.listed)}</TD>
                          <TD className="text-right">
                            <SalesCell vol={m.stats?.vol24} sure={m.stats?.sure24} commodity={commodity} />
                          </TD>
                          <TD className="text-right">{current ? '—' : <Pct value={diff} />}</TD>
                        </TR>
                      )
                    })}
                </TBody>
              </Table>
            )}
          </Card>
        </TabsContent>

        <TabsContent value="recipes" className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Produzido por</CardTitle>
            </CardHeader>
            <CardContent className="space-y-1 px-3">
              {!d?.made_by.length && <p className="px-2 text-sm text-muted">Nenhuma receita produz este item.</p>}
              {d?.made_by.map((r) => (
                <Link key={r.recipe_id} to={`/crafting?recipe=${r.recipe_id}`} className="flex items-center justify-between rounded-md px-2 py-1.5 text-sm hover:bg-surface-2">
                  <span>
                    {r.name} <span className="text-xs text-muted">· {r.profession}</span>
                  </span>
                  <span className="text-xs">
                    custo <Money copper={r.cost_unit} /> · lucro <Money copper={r.profit_unit} colorize />
                  </span>
                </Link>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Usado em</CardTitle>
            </CardHeader>
            <CardContent className="max-h-96 space-y-1 overflow-y-auto px-3">
              {!d?.used_in.length && <p className="px-2 text-sm text-muted">Não é reagente de nenhuma receita.</p>}
              {d?.used_in.map((r) => (
                <Link key={r.recipe_id} to={`/crafting?recipe=${r.recipe_id}`} className="flex items-center justify-between rounded-md px-2 py-1.5 text-sm hover:bg-surface-2">
                  <span>
                    {r.name} <span className="text-xs text-muted">· {r.profession} · ×{r.quantity}</span>
                  </span>
                  <Money copper={r.profit_unit} colorize className="text-xs" />
                </Link>
              ))}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      <AlertDialog itemId={id} open={alertOpen} onOpenChange={setAlertOpen} current={st?.ask ?? null} />
      <AddToListDialog itemId={id} open={listOpen} onOpenChange={setListOpen} />
    </div>
  )
}
