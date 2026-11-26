import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowLeft, Calculator, Search, Star } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { EmptyState, ErrorState, ItemName, LiquidityBadge, Money, PageHeader, Pagination, Pct, SalesCell, SortHeader, TableSkeleton, useDebounced } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Tip } from '@/components/ui/overlays'
import { Badge, Card, Input, Select, Table, TBody, TD, TH, THead, TR } from '@/components/ui/primitives'
import { useFavoriteToggle, usePageSize } from '@/hooks/queries'
import { api } from '@/lib/api'
import { formatNumber } from '@/lib/format'
import type { Page, RecipeRow } from '@/lib/types'
import { cn } from '@/lib/utils'

type Sort = 'name' | 'profit' | 'margin' | 'roi' | 'cost' | 'price' | 'liquidity' | 'volume' | 'opportunity'

export default function ProfessionDetail() {
  const { professionId } = useParams()
  const pid = Number(professionId)
  const navigate = useNavigate()
  const fav = useFavoriteToggle()
  const [search, setSearch] = useState('')
  const debounced = useDebounced(search)
  const [category, setCategory] = useState('')
  const [status, setStatus] = useState('all')
  const [favorites, setFavorites] = useState(false)
  const [sort, setSort] = useState<Sort>('opportunity')
  const [order, setOrder] = useState<'asc' | 'desc'>('desc')
  const [page, setPage] = useState(1)
  const pageSize = usePageSize()
  useEffect(() => setPage(1), [debounced, category, status, favorites, sort, order])

  const prof = useQuery({ queryKey: ['profession', pid], queryFn: () => api.get<{ id: number; name: string; categories: { name: string; recipes: number; profitable: number; avg_margin_pct: number | null }[] }>(`/professions/${pid}`) })
  const q = useQuery({
    queryKey: ['recipes', pid, debounced, category, status, favorites, sort, order, page],
    queryFn: () => api.get<Page<RecipeRow>>('/recipes', { profession_id: pid, search: debounced, category, status, favorites: favorites || undefined, sort, order, page, page_size: pageSize }),
    placeholderData: keepPreviousData,
  })
  const onSort = (f: Sort) => {
    if (f === sort) setOrder((o) => (o === 'asc' ? 'desc' : 'asc'))
    else {
      setSort(f)
      setOrder(f === 'name' || f === 'cost' ? 'asc' : 'desc')
    }
  }
  if (prof.error) return <ErrorState error={prof.error} onRetry={prof.refetch} />
  return (
    <div>
      <Link to="/professions" className="mb-3 inline-flex items-center gap-1 text-xs text-muted hover:text-text">
        <ArrowLeft className="h-3.5 w-3.5" /> Professions
      </Link>
      <PageHeader title={prof.data?.name ?? '…'} description="Receitas, ingredientes e rentabilidade com preços do mercado atual" />

      <div className="mb-3 flex gap-2 overflow-x-auto pb-1">
        <button
          onClick={() => setCategory('')}
          className={cn('shrink-0 cursor-pointer rounded-full border px-3 py-1 text-xs', !category ? 'border-gold/50 bg-gold-soft text-gold' : 'border-border text-text-2 hover:border-border-strong')}
        >
          Todas
        </button>
        {prof.data?.categories.map((c) => (
          <button
            key={c.name}
            onClick={() => setCategory(c.name === '—' ? '' : c.name)}
            className={cn('shrink-0 cursor-pointer rounded-full border px-3 py-1 text-xs whitespace-nowrap', category === c.name ? 'border-gold/50 bg-gold-soft text-gold' : 'border-border text-text-2 hover:border-border-strong')}
          >
            {c.name} <span className="text-muted">{c.recipes}</span>
            {c.profitable > 0 && <span className="ml-1 text-profit">·{c.profitable}</span>}
          </button>
        ))}
      </div>

      <Card className="mb-3 flex flex-wrap items-center gap-2 p-3">
        <div className="relative min-w-60 flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Buscar receita ou produto…" className="pl-8" />
        </div>
        <Select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Situação">
          <option value="all">Todas</option>
          <option value="profitable">Lucrativas</option>
          <option value="losing">Com prejuízo</option>
          <option value="incomplete">Sem preço completo</option>
          <option value="no_product">Sem item (encantamentos etc.)</option>
        </Select>
        <Button variant={favorites ? 'default' : 'secondary'} size="sm" onClick={() => setFavorites((f) => !f)}>
          <Star className={cn(favorites && 'fill-current')} /> Favoritas
        </Button>
      </Card>

      <Card>
        {q.error ? (
          <ErrorState error={q.error} onRetry={q.refetch} />
        ) : q.isLoading ? (
          <TableSkeleton rows={12} cols={8} />
        ) : !q.data?.items.length ? (
          <EmptyState title="Nenhuma receita encontrada" />
        ) : (
          <>
            <Table className={cn(q.isFetching && 'opacity-70')}>
              <THead>
                <TR className="hover:bg-transparent">
                  <TH className="w-8" />
                  <TH>
                    <SortHeader label="Receita / produto" field="name" sort={sort} order={order} onSort={onSort} />
                  </TH>
                  <TH>Categoria</TH>
                  <TH className="text-right">Qtd.</TH>
                  <TH className="text-right">
                    <SortHeader label="Custo un." field="cost" sort={sort} order={order} onSort={onSort} align="right" />
                  </TH>
                  <TH className="text-right">
                    <SortHeader label="Preço" field="price" sort={sort} order={order} onSort={onSort} align="right" />
                  </TH>
                  <TH className="text-right">
                    <SortHeader label="Lucro un." field="profit" sort={sort} order={order} onSort={onSort} align="right" />
                  </TH>
                  <TH className="text-right">
                    <SortHeader label="Margem" field="margin" sort={sort} order={order} onSort={onSort} align="right" />
                  </TH>
                  <TH className="text-right">
                    <SortHeader label="Vendas 24h" field="volume" sort={sort} order={order} onSort={onSort} align="right" />
                  </TH>
                  <TH>
                    <SortHeader label="Liquidez" field="liquidity" sort={sort} order={order} onSort={onSort} />
                  </TH>
                  <TH />
                </TR>
              </THead>
              <TBody>
                {q.data.items.map((r) => {
                  const p = r.profit
                  return (
                    <TR key={r.id} className="cursor-pointer" onClick={() => navigate(`/crafting?recipe=${r.id}`)}>
                      <TD onClick={(e) => e.stopPropagation()}>
                        <button type="button" aria-label="Favoritar receita" className="cursor-pointer text-muted hover:text-gold" onClick={() => fav.mutate({ recipeId: r.id, favorite: r.favorite })}>
                          <Star className={cn('h-4 w-4', r.favorite && 'fill-gold text-gold')} />
                        </button>
                      </TD>
                      <TD className="max-w-[300px]">
                        <ItemName
                          name={r.name}
                          quality={r.product?.quality}
                          icon={r.product?.icon_url}
                          sub={
                            <>
                              {r.product ? r.product.name : 'sem item (serviço/encantamento)'} · {r.ingredient_count} ingredientes
                              {r.source === 'manual' && ' · manual'}
                            </>
                          }
                        />
                      </TD>
                      <TD className="text-xs text-text-2">{r.category}</TD>
                      <TD className="num text-right text-text-2">{formatNumber(r.yield_qty, 2)}</TD>
                      <TD className="text-right">
                        {p?.cost_complete ? (
                          <Money copper={p.cost_unit} />
                        ) : (
                          <Tip content={`${p?.missing_prices ?? '?'} ingrediente(s) sem preço no mercado/NPC`}>
                            <span>
                              <Badge variant="warn">incompleto</Badge>
                            </span>
                          </Tip>
                        )}
                      </TD>
                      <TD className="text-right">
                        <Money copper={p?.sell_price_unit} />
                        {p?.sell_channel === 'vendor' && <div className="text-[10px] text-muted">NPC</div>}
                      </TD>
                      <TD className="text-right font-medium">
                        <Money copper={p?.profit_unit} colorize signed />
                      </TD>
                      <TD className="text-right">
                        <Pct value={p?.margin_pct} />
                      </TD>
                      <TD className="text-right">
                        <SalesCell vol={p?.vol24} sure={p?.sure24} commodity={p?.is_commodity} />
                      </TD>
                      <TD>{p?.liquidity !== null && p?.liquidity !== undefined ? <LiquidityBadge score={p.liquidity} /> : <span className="text-xs text-muted">—</span>}</TD>
                      <TD>
                        <Calculator className="h-4 w-4 text-muted" />
                      </TD>
                    </TR>
                  )
                })}
              </TBody>
            </Table>
            <Pagination page={q.data.page} pages={q.data.pages} total={q.data.total} pageSize={pageSize} onPage={setPage} />
          </>
        )}
      </Card>
    </div>
  )
}
