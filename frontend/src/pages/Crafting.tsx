import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Calculator, Clock, ExternalLink, Hammer, History, Info, Pencil, Search, ShoppingCart, Star, TrendingUp } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { EmptyState, ErrorState, ItemIcon, ItemName, LastSold, Money, MoneyInput, PageHeader, Pct, SalesCell, TableSkeleton, useDebounced } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Switch, Tip } from '@/components/ui/overlays'
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, Label, Select, Skeleton, Table, TBody, TD, TH, THead, TR } from '@/components/ui/primitives'
import { useFavoriteToggle, useSettings } from '@/hooks/queries'
import { api, errorMessage } from '@/lib/api'
import { formatNumber, formatPlainPct } from '@/lib/format'
import type { Page, RecipeDetail, RecipeRow } from '@/lib/types'
import { cn, PRICE_SOURCE_LABEL } from '@/lib/utils'
import { RecipeFormDialog } from './RecipeForm'

interface CalcResult {
  recipe: { id: number; name: string; profession: string; category: string | null; yield_qty: number; product: { id: number; name: string; icon_url: string | null; quality: string | null } | null; cooldown: { id: number; name: string; duration_minutes: number } | null }
  market_key: string
  fee_pct: number
  buy_strategy: string
  crafts: number
  desired_qty: number
  expected_output: number
  yield_is_average: boolean
  complete: boolean
  missing_prices: string[]
  ingredients: {
    item_id: number
    name: string
    icon_url: string | null
    qty_per_craft: number
    total_qty: number
    from_inventory: number
    to_buy: number
    unit_price: number | null
    price_source: string
    ah_price: number | null
    vendor_price: number | null
    replacement_cost: number | null
    cash_outlay: number | null
    historical_cost: number | null
    historical_estimated: boolean
    market_value: number | null
    market_value_channel: string
  }[]
  costs: { replacement: number | null; historical: number | null; cash_outlay: number | null; materials_market_value: number | null; additional: number; per_craft: number | null; per_unit: number | null }
  scenarios: { key: string; label: string; available: boolean; sell_price_unit: number | null; channel: string; gross_revenue: number | null; fee: number | null; net_revenue: number | null; profit: number | null; profit_unit: number | null; margin_pct: number | null; roi_pct: number | null; profit_cash: number | null; profit_historical: number | null }[]
  primary: string
  craft_vs_sell: { recommendation: 'craft' | 'sell_materials' | 'unknown'; craft_net: number | null; materials_value: number | null; difference: number | null }
  market: { vol24: number | null; sure24: number | null; listed: number | null; depth5: number | null; last_sold_t: number | null; is_commodity: boolean | null }
}

function RecipePicker({ onPick, selected }: { onPick: (id: number) => void; selected: number | null }) {
  const [q, setQ] = useState('')
  const debounced = useDebounced(q)
  const [onlyFav, setOnlyFav] = useState(false)
  const list = useQuery({
    queryKey: ['recipe-picker', debounced, onlyFav],
    queryFn: () => api.get<Page<RecipeRow>>('/recipes', { search: debounced, favorites: onlyFav || undefined, sort: debounced || onlyFav ? 'name' : 'opportunity', order: debounced || onlyFav ? 'asc' : 'desc', page_size: 30 }),
    placeholderData: keepPreviousData,
  })
  return (
    <Card className="flex flex-col">
      <CardHeader className="pb-2">
        <CardTitle>Receita</CardTitle>
        <button onClick={() => setOnlyFav((f) => !f)} className={cn('inline-flex cursor-pointer items-center gap-1 text-xs', onlyFav ? 'text-gold' : 'text-muted hover:text-text')}>
          <Star className={cn('h-3.5 w-3.5', onlyFav && 'fill-gold')} /> Favoritas
        </button>
      </CardHeader>
      <div className="px-4 pb-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar receita ou produto…" className="pl-8" aria-label="Buscar receita" />
        </div>
        {!debounced && !onlyFav && <p className="mt-1.5 text-[11px] text-muted">Sugestões: melhores oportunidades agora</p>}
      </div>
      <div className="max-h-[420px] min-h-40 flex-1 overflow-y-auto px-2 pb-2">
        {list.isLoading && <TableSkeleton rows={6} cols={1} />}
        {list.data?.items.length === 0 && <p className="px-2 py-4 text-center text-sm text-muted">Nenhuma receita.</p>}
        {list.data?.items.map((r) => (
          <button
            key={r.id}
            onClick={() => onPick(r.id)}
            className={cn('flex w-full cursor-pointer items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left hover:bg-surface-2', selected === r.id && 'bg-surface-3')}
          >
            <ItemName name={r.name} quality={r.product?.quality} icon={r.product?.icon_url} size={22} sub={r.profession.name} />
            <Money copper={r.profit?.profit_unit} colorize className="text-xs" />
          </button>
        ))}
      </div>
    </Card>
  )
}

export default function Crafting() {
  const [params, setParams] = useSearchParams()
  const recipeId = params.get('recipe') ? Number(params.get('recipe')) : null
  const [qty, setQty] = useState(params.get('qty') ?? '1')
  const [useInventory, setUseInventory] = useState(true)
  const [character, setCharacter] = useState('')
  const [buyStrategy, setBuyStrategy] = useState('')
  const [primary, setPrimary] = useState('ask')
  const [manual, setManual] = useState<number | null>(null)
  const [target, setTarget] = useState<number | null>(null)
  const [additional, setAdditional] = useState<number | null>(null)
  const [overrides, setOverrides] = useState<Record<number, number | null>>({})
  const [editOpen, setEditOpen] = useState(false)
  const { data: settings } = useSettings()
  const characters = (settings?.settings['profile.characters'] as string[]) ?? []
  const fav = useFavoriteToggle()
  const qc = useQueryClient()

  useEffect(() => {
    setOverrides({})
    setManual(null)
    setTarget(null)
  }, [recipeId])

  const pick = (id: number) => setParams({ recipe: String(id), qty }, { replace: false })
  const qtyNum = Number(qty.replace(',', '.'))
  const debouncedInputs = useDebounced(JSON.stringify({ qtyNum, useInventory, character, buyStrategy, primary, manual, target, additional, overrides }), 250)

  const detail = useQuery({ queryKey: ['recipe', recipeId], queryFn: () => api.get<RecipeDetail>(`/recipes/${recipeId}`), enabled: !!recipeId })
  const calc = useQuery({
    queryKey: ['calc', recipeId, debouncedInputs],
    enabled: !!recipeId && qtyNum > 0,
    placeholderData: keepPreviousData,
    queryFn: () => {
      const ingredient_prices: Record<string, number> = {}
      Object.entries(overrides).forEach(([k, v]) => {
        if (v !== null && v !== undefined) ingredient_prices[k] = v
      })
      return api.post<CalcResult>('/crafting/calculate', {
        recipe_id: recipeId,
        quantity: qtyNum,
        use_inventory: useInventory,
        character: character || null,
        buy_strategy: buyStrategy || null,
        primary,
        manual_price_copper: manual,
        target_price_copper: target,
        additional_cost_per_craft: additional,
        ingredient_prices,
      })
    },
  })
  const toList = useMutation({
    mutationFn: () => api.post<{ id: number; added_items: number; name: string }>('/shopping-lists/from-recipe', { recipe_id: recipeId, quantity: qtyNum, subtract_inventory: useInventory }),
    onSuccess: (r) => {
      toast.success(`Lista "${r.name}" criada com ${r.added_items} itens`, { action: { label: 'Abrir', onClick: () => (window.location.href = '/materials?tab=shopping') } })
      qc.invalidateQueries({ queryKey: ['shopping-lists'] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const useCd = useMutation({
    mutationFn: () => api.post(`/cooldowns/${detail.data?.cooldown?.id}/use`, { recipe_id: recipeId }),
    onSuccess: () => {
      toast.success('Uso do cooldown registrado')
      qc.invalidateQueries()
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  const r = calc.data
  const prim = useMemo(() => r?.scenarios.find((s) => s.key === r.primary), [r])
  const d = detail.data

  return (
    <div>
      <PageHeader icon={<Calculator />} title="Crafting Calculator" description="Custo de fabricação, receita líquida após a taxa do AH, lucro, margem, ROI e comparação fabricar × vender materiais" />
      <div className="grid gap-4 xl:grid-cols-[320px_1fr]">
        <div className="flex flex-col gap-4">
          <RecipePicker onPick={pick} selected={recipeId} />
          {recipeId && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle>Parâmetros</CardTitle>
              </CardHeader>
              <CardContent className="grid gap-3">
                <Field label="Quantidade a produzir (itens)">
                  <Input value={qty} inputMode="decimal" onChange={(e) => setQty(e.target.value.replace(/[^0-9.,]/g, ''))} aria-label="Quantidade" />
                </Field>
                <Field label="Preço de compra dos materiais">
                  <Select value={buyStrategy} onChange={(e) => setBuyStrategy(e.target.value)}>
                    <option value="">Padrão das configurações</option>
                    <option value="ask">Menor preço anunciado</option>
                    <option value="median">Mediana</option>
                  </Select>
                </Field>
                <Field label="Cenário principal de venda">
                  <Select value={primary} onChange={(e) => setPrimary(e.target.value)}>
                    <option value="ask">Menor preço anunciado</option>
                    <option value="median">Preço mediano</option>
                    <option value="manual">Preço manual</option>
                    <option value="target">Preço-alvo</option>
                  </Select>
                </Field>
                <Field label="Preço manual de venda (un.)">
                  <MoneyInput value={manual} onChange={setManual} />
                </Field>
                <Field label="Preço-alvo de venda (un.)">
                  <MoneyInput value={target} onChange={setTarget} />
                </Field>
                <Field label="Custo adicional por craft" hint="Ex.: depósito do AH, combustível… (vazio = padrão das configurações)">
                  <MoneyInput value={additional} onChange={setAdditional} />
                </Field>
                <div className="flex items-center justify-between rounded-md border border-border bg-surface-2 px-3 py-2">
                  <Label htmlFor="inv">Usar meu inventário</Label>
                  <Switch id="inv" checked={useInventory} onCheckedChange={setUseInventory} />
                </div>
                {useInventory && characters.length > 1 && (
                  <Field label="Personagem">
                    <Select value={character} onChange={(e) => setCharacter(e.target.value)}>
                      <option value="">Todos</option>
                      {characters.map((c) => (
                        <option key={c}>{c}</option>
                      ))}
                    </Select>
                  </Field>
                )}
              </CardContent>
            </Card>
          )}
        </div>

        <div className="min-w-0">
          {!recipeId ? (
            <Card>
              <EmptyState icon={<Hammer />} title="Selecione uma receita" description="Escolha uma receita ao lado (ou abra uma a partir do Dashboard/Professions) para calcular custos e lucro." />
            </Card>
          ) : calc.error ? (
            <Card>
              <ErrorState error={calc.error} onRetry={calc.refetch} />
            </Card>
          ) : !r || !d ? (
            <div className="grid gap-3">
              <Skeleton className="h-24" />
              <Skeleton className="h-64" />
            </div>
          ) : (
            <div className={cn('grid gap-4', calc.isFetching && 'opacity-80')}>
              {/* Header */}
              <Card className="p-4">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="flex items-center gap-3">
                    <ItemIcon url={r.recipe.product?.icon_url} quality={r.recipe.product?.quality} size={48} />
                    <div>
                      <h2 className={cn('text-lg font-semibold', r.recipe.product?.quality && `q-${r.recipe.product.quality}`)}>{r.recipe.name}</h2>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
                        <Badge>{r.recipe.profession}</Badge>
                        {r.recipe.category && <span>{r.recipe.category}</span>}
                        <span>
                          Produz <b className="num text-text-2">{formatNumber(r.recipe.yield_qty, 2)}</b> por craft{r.yield_is_average && ' (média)'}
                        </span>
                        <span>
                          · <b className="num text-text-2">{r.crafts}</b> crafts → <b className="num text-text-2">{formatNumber(r.expected_output, 2)}</b> itens
                        </span>
                        {d.source === 'manual' && <Badge variant="info">manual</Badge>}
                        {r.recipe.cooldown && (
                          <Badge variant="warn">
                            <Clock className="h-3 w-3" /> {r.recipe.cooldown.name}: {Math.round(r.recipe.cooldown.duration_minutes / 60)}h
                          </Badge>
                        )}
                        {!r.recipe.product && <Badge variant="outline">sem item: informe preço manual</Badge>}
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button variant="secondary" size="sm" onClick={() => fav.mutate({ recipeId: d.id, favorite: d.favorite })}>
                      <Star className={cn(d.favorite && 'fill-gold text-gold')} />
                    </Button>
                    <Button variant="secondary" size="sm" onClick={() => toList.mutate()} disabled={toList.isPending}>
                      <ShoppingCart /> Lista de compras
                    </Button>
                    {d.cooldown && (
                      <Button variant="secondary" size="sm" onClick={() => useCd.mutate()} disabled={useCd.isPending}>
                        <Clock /> Registrar uso
                      </Button>
                    )}
                    <Button variant="secondary" size="sm" asChild>
                      <Link to={`/history?recipe=${d.id}`}>
                        <History /> Histórico
                      </Link>
                    </Button>
                    {r.recipe.product && (
                      <Button variant="secondary" size="sm" asChild>
                        <Link to={`/items/${r.recipe.product.id}`}>
                          <ExternalLink /> Item
                        </Link>
                      </Button>
                    )}
                    {d.source === 'manual' && (
                      <Button variant="secondary" size="sm" onClick={() => setEditOpen(true)}>
                        <Pencil /> Editar
                      </Button>
                    )}
                  </div>
                </div>
                {!r.complete && (
                  <div className="mt-3 rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-xs text-warn">
                    Sem preço de mercado/NPC para: {r.missing_prices.join(', ')}. Informe um preço manual no ingrediente para completar o cálculo.
                  </div>
                )}
              </Card>

              {/* KPIs */}
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4 2xl:grid-cols-7">
                <Kpi label="Custo total" hint="Custo econômico: todos os materiais a preço de reposição (inclusive os do inventário) + custos adicionais.">
                  <Money copper={r.costs.replacement} />
                </Kpi>
                <Kpi label="Custo por item">
                  <Money copper={r.costs.per_unit} />
                </Kpi>
                <Kpi label="Preço de venda (un.)" hint={prim?.channel === 'vendor' ? 'Vender ao NPC rende mais que o AH líquido de taxa.' : undefined}>
                  <Money copper={prim?.sell_price_unit} />
                  {prim?.channel === 'vendor' && <span className="ml-1 text-[10px] text-muted">NPC</span>}
                </Kpi>
                <Kpi label={`Taxa AH (${formatPlainPct(r.fee_pct, 0)})`}>
                  <Money copper={prim?.fee} />
                </Kpi>
                <Kpi label="Lucro total" tone={prim?.profit}>
                  <Money copper={prim?.profit} colorize signed />
                </Kpi>
                <Kpi label="Lucro por item" tone={prim?.profit_unit}>
                  <Money copper={prim?.profit_unit} colorize signed />
                </Kpi>
                <Kpi label="Margem · ROI">
                  <Pct value={prim?.margin_pct} /> <span className="text-muted">·</span> <Pct value={prim?.roi_pct} />
                </Kpi>
              </div>

              {/* Scenarios */}
              <Card>
                <CardHeader>
                  <div>
                    <CardTitle>Comparação de preços de venda</CardTitle>
                    <CardDescription>Receita líquida = preço × quantidade − taxa do AH (vendas ao NPC não pagam taxa)</CardDescription>
                  </div>
                </CardHeader>
                <Table>
                  <THead>
                    <TR className="hover:bg-transparent">
                      <TH>Cenário</TH>
                      <TH className="text-right">Preço un.</TH>
                      <TH className="text-right">Receita bruta</TH>
                      <TH className="text-right">Taxa</TH>
                      <TH className="text-right">Receita líquida</TH>
                      <TH className="text-right">Lucro</TH>
                      <TH className="text-right">Lucro un.</TH>
                      <TH className="text-right">Margem</TH>
                      <TH className="text-right">ROI</TH>
                    </TR>
                  </THead>
                  <TBody>
                    {r.scenarios.map((s) => (
                      <TR key={s.key} className={cn(s.key === r.primary && 'bg-gold-soft hover:bg-gold-soft')}>
                        <TD>
                          <span className="font-medium">{s.label}</span>
                          {s.channel === 'vendor' && <span className="ml-1.5 text-[10px] text-muted">via NPC</span>}
                        </TD>
                        {s.available ? (
                          <>
                            <TD className="text-right">
                              <Money copper={s.sell_price_unit} />
                            </TD>
                            <TD className="text-right">
                              <Money copper={s.gross_revenue} />
                            </TD>
                            <TD className="text-right text-text-2">
                              <Money copper={s.fee} />
                            </TD>
                            <TD className="text-right">
                              <Money copper={s.net_revenue} />
                            </TD>
                            <TD className="text-right font-medium">
                              <Money copper={s.profit} colorize signed />
                            </TD>
                            <TD className="text-right">
                              <Money copper={s.profit_unit} colorize signed />
                            </TD>
                            <TD className="text-right">
                              <Pct value={s.margin_pct} />
                            </TD>
                            <TD className="text-right">
                              <Pct value={s.roi_pct} />
                            </TD>
                          </>
                        ) : (
                          <TD colSpan={8} className="text-xs text-muted">
                            {s.key === 'manual' || s.key === 'target' ? 'Informe o preço nos parâmetros para comparar.' : 'Sem preço de mercado para o produto.'}
                          </TD>
                        )}
                      </TR>
                    ))}
                  </TBody>
                </Table>
              </Card>

              {/* Ingredients */}
              <Card>
                <CardHeader>
                  <div>
                    <CardTitle>Ingredientes</CardTitle>
                    <CardDescription>Compra pelo canal mais barato (AH ou NPC). Material do inventário não é gratuito: entra no custo a preço de reposição.</CardDescription>
                  </div>
                </CardHeader>
                <Table>
                  <THead>
                    <TR className="hover:bg-transparent">
                      <TH>Ingrediente</TH>
                      <TH className="text-right">Por craft</TH>
                      <TH className="text-right">Total</TH>
                      <TH className="text-right">Do inventário</TH>
                      <TH className="text-right">A comprar</TH>
                      <TH>Preço unitário</TH>
                      <TH className="text-right">Custo (reposição)</TH>
                      <TH className="text-right">Desembolso</TH>
                      <TH className="text-right">Se vendido</TH>
                    </TR>
                  </THead>
                  <TBody>
                    {r.ingredients.map((i) => (
                      <TR key={i.item_id}>
                        <TD>
                          <Link to={`/items/${i.item_id}`} className="hover:underline">
                            <ItemName name={i.name} icon={i.icon_url} size={22} sub={PRICE_SOURCE_LABEL[i.price_source] ?? i.price_source} />
                          </Link>
                        </TD>
                        <TD className="num text-right">{formatNumber(i.qty_per_craft, 2)}</TD>
                        <TD className="num text-right font-medium">{formatNumber(i.total_qty, 2)}</TD>
                        <TD className="num text-right text-text-2">{i.from_inventory ? formatNumber(i.from_inventory) : '—'}</TD>
                        <TD className="num text-right">{formatNumber(i.to_buy, 2)}</TD>
                        <TD className="min-w-[230px]">
                          <div className="flex items-center gap-2">
                            <Money copper={i.unit_price} className={cn('w-20', overrides[i.item_id] !== undefined && overrides[i.item_id] !== null && 'text-gold')} />
                            <Tip content={<>AH: {i.ah_price !== null ? <Money copper={i.ah_price} /> : '—'} · NPC: {i.vendor_price !== null ? <Money copper={i.vendor_price} /> : '—'}</>}>
                              <Info className="h-3.5 w-3.5 shrink-0 cursor-help text-muted" />
                            </Tip>
                            <OverrideInput value={overrides[i.item_id] ?? null} onChange={(v) => setOverrides((o) => ({ ...o, [i.item_id]: v }))} />
                          </div>
                        </TD>
                        <TD className="text-right">
                          <Money copper={i.replacement_cost} />
                        </TD>
                        <TD className="text-right text-text-2">
                          <Money copper={i.cash_outlay} />
                        </TD>
                        <TD className="text-right text-text-2">
                          <Money copper={i.market_value} />
                        </TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              </Card>

              <div className="grid gap-4 lg:grid-cols-3">
                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle>Visões de custo</CardTitle>
                      <CardDescription>Lucro econômico × desembolso de caixa</CardDescription>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-2 text-sm">
                    <Row label="Custo de reposição" hint="Todos os materiais ao preço de compra atual. Base do lucro econômico.">
                      <Money copper={r.costs.replacement} />
                    </Row>
                    <Row label="Custo histórico de aquisição" hint="Inventário pelo custo que você registrou; o restante ao preço atual.">
                      <Money copper={r.costs.historical} />
                      {r.ingredients.some((i) => i.historical_estimated) && <span className="ml-1 text-[10px] text-warn">parcial</span>}
                    </Row>
                    <Row label="Desembolso de caixa" hint="Somente o que você ainda precisa comprar.">
                      <Money copper={r.costs.cash_outlay} />
                    </Row>
                    <Row label="Valor de mercado dos materiais" hint="Quanto você receberia vendendo os materiais (líquido de taxa ou ao NPC).">
                      <Money copper={r.costs.materials_market_value} />
                    </Row>
                    <div className="border-t border-border pt-2" />
                    <Row label="Lucro econômico">
                      <Money copper={prim?.profit} colorize signed />
                    </Row>
                    <Row label="Lucro sobre custo histórico">
                      <Money copper={prim?.profit_historical} colorize signed />
                    </Row>
                    <Row label="Resultado de caixa">
                      <Money copper={prim?.profit_cash} colorize signed />
                    </Row>
                  </CardContent>
                </Card>

                <Card className={cn(r.craft_vs_sell.recommendation === 'craft' && 'border-profit/30', r.craft_vs_sell.recommendation === 'sell_materials' && 'border-loss/30')}>
                  <CardHeader>
                    <div>
                      <CardTitle>Fabricar × vender materiais</CardTitle>
                      <CardDescription>Cenário principal: {prim?.label ?? '—'}</CardDescription>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-2 text-sm">
                    <Row label="Receita líquida fabricando">
                      <Money copper={r.craft_vs_sell.craft_net} />
                    </Row>
                    <Row label="Vendendo os materiais">
                      <Money copper={r.craft_vs_sell.materials_value} />
                    </Row>
                    <Row label="Diferença (após custos adicionais)">
                      <Money copper={r.craft_vs_sell.difference} colorize signed />
                    </Row>
                    <div
                      className={cn(
                        'mt-2 rounded-md px-3 py-2 text-center text-sm font-semibold',
                        r.craft_vs_sell.recommendation === 'craft' ? 'bg-profit-soft text-profit' : r.craft_vs_sell.recommendation === 'sell_materials' ? 'bg-loss-soft text-loss' : 'bg-surface-3 text-muted',
                      )}
                    >
                      {r.craft_vs_sell.recommendation === 'craft' ? 'Fabricar agrega valor' : r.craft_vs_sell.recommendation === 'sell_materials' ? 'Vender os materiais rende mais' : 'Dados insuficientes para comparar'}
                    </div>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader>
                    <div>
                      <CardTitle className="flex items-center gap-2">
                        <TrendingUp className="h-4 w-4 text-muted" /> Mercado do produto
                      </CardTitle>
                      <CardDescription>{r.market_key}</CardDescription>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-2 text-sm">
                    <Row label="Vendas 24h">
                      <SalesCell vol={r.market.vol24} sure={r.market.sure24} commodity={r.market.is_commodity} />
                    </Row>
                    <Row label="Disponível no AH">
                      <span className="num">{formatNumber(r.market.listed)}</span>
                    </Row>
                    <Row label="Profundidade (5%)">
                      <span className="num">{formatNumber(r.market.depth5)}</span>
                    </Row>
                    <Row label="Última venda">
                      <LastSold t={r.market.last_sold_t} />
                    </Row>
                    {r.market.vol24 !== null && qtyNum > (r.market.vol24 || 0) && (
                      <p className="rounded-md bg-warn/10 px-2 py-1.5 text-xs text-warn">Você planeja produzir mais do que o volume vendido nas últimas 24h.</p>
                    )}
                  </CardContent>
                </Card>
              </div>
            </div>
          )}
        </div>
      </div>
      {d && d.source === 'manual' && <RecipeFormDialog open={editOpen} onOpenChange={setEditOpen} recipe={d} />}
    </div>
  )
}

function Kpi({ label, children, tone, hint }: { label: string; children: React.ReactNode; tone?: number | null; hint?: string }) {
  return (
    <div className={cn('rounded-lg border bg-surface px-3 py-2.5', tone !== undefined && tone !== null ? (tone >= 0 ? 'border-profit/25' : 'border-loss/25') : 'border-border')}>
      <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-muted">
        {label}
        {hint && (
          <Tip content={hint}>
            <Info className="h-3 w-3 cursor-help" />
          </Tip>
        )}
      </div>
      <div className="mt-1 text-[15px] font-semibold">{children}</div>
    </div>
  )
}

function Row({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="flex items-center gap-1 text-text-2">
        {label}
        {hint && (
          <Tip content={hint}>
            <Info className="h-3 w-3 cursor-help text-muted" />
          </Tip>
        )}
      </span>
      <span className="text-right">{children}</span>
    </div>
  )
}

function OverrideInput({ value, onChange }: { value: number | null; onChange: (v: number | null) => void }) {
  const [open, setOpen] = useState(value !== null)
  if (!open)
    return (
      <Button variant="ghost" size="xs" onClick={() => setOpen(true)} className="text-muted">
        manual
      </Button>
    )
  return (
    <div className="flex items-center gap-1">
      <MoneyInput value={value} onChange={onChange} className="w-44 [&_input]:h-7 [&_input]:text-xs" />
      <Button
        variant="ghost"
        size="xs"
        onClick={() => {
          onChange(null)
          setOpen(false)
        }}
      >
        ×
      </Button>
    </div>
  )
}
