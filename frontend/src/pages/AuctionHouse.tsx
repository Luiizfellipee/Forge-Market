import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Search, Star, Store, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  Delta,
  EmptyState,
  ErrorState,
  ItemName,
  LastSold,
  LiquidityBadge,
  Money,
  PageHeader,
  Pagination,
  SalesCell,
  SortHeader,
  Sparkline,
  TableSkeleton,
  useDebounced,
} from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, Input, Select, Table, TBody, TD, TH, THead, TR } from '@/components/ui/primitives'
import { useFavoriteToggle, usePageSize } from '@/hooks/queries'
import { api } from '@/lib/api'
import { formatNumber, formatTime } from '@/lib/format'
import type { MarketRow, Page, Profession } from '@/lib/types'
import { cn } from '@/lib/utils'

type Sort = 'name' | 'id' | 'ask' | 'median' | 'listed' | 'vol24' | 'last_sold' | 'change24'

export default function AuctionHouse() {
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState(params.get('q') ?? '')
  const debounced = useDebounced(search, 300)
  const [cls, setCls] = useState(params.get('class') ?? '')
  const [sub, setSub] = useState('')
  const [profession, setProfession] = useState(params.get('profession') ?? '')
  const [favorites, setFavorites] = useState(params.get('fav') === '1')
  const [commodity, setCommodity] = useState('')
  const [minVol, setMinVol] = useState('')
  const [sort, setSort] = useState<Sort>('vol24')
  const [order, setOrder] = useState<'asc' | 'desc'>('desc')
  const [page, setPage] = useState(1)
  const pageSize = usePageSize()
  const navigate = useNavigate()
  const fav = useFavoriteToggle()

  useEffect(() => setPage(1), [debounced, cls, sub, profession, favorites, commodity, minVol, sort, order])
  useEffect(() => {
    const p: Record<string, string> = {}
    if (debounced) p.q = debounced
    if (cls) p.class = cls
    if (profession) p.profession = profession
    if (favorites) p.fav = '1'
    setParams(p, { replace: true })
  }, [debounced, cls, profession, favorites, setParams])

  const cats = useQuery({ queryKey: ['categories'], queryFn: () => api.get<{ classes: { name: string; count: number; subclasses: { name: string; count: number }[] }[] }>('/market/categories') })
  const profs = useQuery({ queryKey: ['professions'], queryFn: () => api.get<{ professions: Profession[] }>('/professions') })
  const q = useQuery({
    queryKey: ['market-items', debounced, cls, sub, profession, favorites, commodity, minVol, sort, order, page],
    queryFn: () =>
      api.get<Page<MarketRow> & { snapshot_t: number | null; market_key: string }>('/market/items', {
        search: debounced,
        item_class: cls,
        item_subclass: sub,
        profession_id: profession,
        favorites: favorites || undefined,
        commodity: commodity === '' ? undefined : commodity,
        min_vol24: minVol,
        sort,
        order,
        page,
        page_size: pageSize,
      }),
    placeholderData: keepPreviousData,
  })
  const onSort = (f: Sort) => {
    if (f === sort) setOrder((o) => (o === 'asc' ? 'desc' : 'asc'))
    else {
      setSort(f)
      setOrder(f === 'name' || f === 'id' ? 'asc' : 'desc')
    }
  }
  const subclasses = cats.data?.classes.find((c) => c.name === cls)?.subclasses ?? []
  const hasFilters = !!(debounced || cls || sub || profession || favorites || commodity || minVol)

  return (
    <div>
      <PageHeader
        icon={<Store />}
        title="Auction House"
        description={q.data?.snapshot_t ? `${q.data.market_key} · snapshot das ${formatTime(q.data.snapshot_t)} · filtros e ordenação no servidor` : 'Mercado do Auction House'}
      />
      <Card className="mb-3 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-60 flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Nome ou ID do item…" className="pl-8" aria-label="Buscar item" />
          </div>
          <Select value={cls} onChange={(e) => { setCls(e.target.value); setSub('') }} aria-label="Categoria">
            <option value="">Todas as categorias</option>
            {cats.data?.classes.map((c) => (
              <option key={c.name} value={c.name}>
                {c.name} ({c.count})
              </option>
            ))}
          </Select>
          {cls && subclasses.length > 1 && (
            <Select value={sub} onChange={(e) => setSub(e.target.value)} aria-label="Subcategoria">
              <option value="">Todas as subcategorias</option>
              {subclasses.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.name} ({s.count})
                </option>
              ))}
            </Select>
          )}
          <Select value={profession} onChange={(e) => setProfession(e.target.value)} aria-label="Profissão relacionada">
            <option value="">Qualquer profissão</option>
            {profs.data?.professions.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </Select>
          <Select value={commodity} onChange={(e) => setCommodity(e.target.value)} aria-label="Tipo de item">
            <option value="">Commodities e equipamentos</option>
            <option value="true">Só commodities</option>
            <option value="false">Só não-commodities</option>
          </Select>
          <Input value={minVol} onChange={(e) => setMinVol(e.target.value.replace(/\D/g, ''))} placeholder="Vendas 24h ≥" className="w-32" aria-label="Volume mínimo" />
          <Button variant={favorites ? 'default' : 'secondary'} size="sm" onClick={() => setFavorites((f) => !f)}>
            <Star className={cn(favorites && 'fill-current')} /> Favoritos
          </Button>
          {hasFilters && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setSearch('')
                setCls('')
                setSub('')
                setProfession('')
                setFavorites(false)
                setCommodity('')
                setMinVol('')
              }}
            >
              <X /> Limpar
            </Button>
          )}
        </div>
      </Card>

      <Card>
        {q.error ? (
          <ErrorState error={q.error} onRetry={q.refetch} />
        ) : q.isLoading ? (
          <TableSkeleton rows={12} cols={8} />
        ) : !q.data?.items.length ? (
          <EmptyState title={q.data?.snapshot_t ? 'Nenhum item encontrado' : 'Nenhum snapshot disponível'} description={q.data?.snapshot_t ? 'Ajuste os filtros de busca.' : 'Aguarde a sincronização ou clique em Atualizar.'} />
        ) : (
          <>
            <Table className={cn(q.isFetching && 'opacity-70 transition-opacity')}>
              <THead>
                <TR className="hover:bg-transparent">
                  <TH className="w-8" />
                  <TH>
                    <SortHeader label="Item" field="name" sort={sort} order={order} onSort={onSort} />
                  </TH>
                  <TH className="hidden text-right 2xl:table-cell">
                    <SortHeader label="ID" field="id" sort={sort} order={order} onSort={onSort} align="right" />
                  </TH>
                  <TH className="hidden 2xl:table-cell">Categoria</TH>
                  <TH className="text-right">
                    <SortHeader label="Menor preço" field="ask" sort={sort} order={order} onSort={onSort} align="right" />
                  </TH>
                  <TH className="text-right">
                    <SortHeader label="Mediana" field="median" sort={sort} order={order} onSort={onSort} align="right" />
                  </TH>
                  <TH className="text-right">
                    <SortHeader label="Disponível" field="listed" sort={sort} order={order} onSort={onSort} align="right" />
                  </TH>
                  <TH className="text-right">
                    <SortHeader label="Vendas 24h" field="vol24" sort={sort} order={order} onSort={onSort} align="right" />
                  </TH>
                  <TH>
                    <SortHeader label="Última venda" field="last_sold" sort={sort} order={order} onSort={onSort} />
                  </TH>
                  <TH className="text-right">
                    <SortHeader label="24h" field="change24" sort={sort} order={order} onSort={onSort} align="right" />
                  </TH>
                  <TH>Tendência 24h</TH>
                  <TH>Liquidez</TH>
                </TR>
              </THead>
              <TBody>
                {q.data.items.map((it) => (
                  <TR key={it.id} className="cursor-pointer" onClick={() => navigate(`/items/${it.id}`)}>
                    <TD onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        aria-label={it.favorite ? 'Remover dos favoritos' : 'Adicionar aos favoritos'}
                        className="cursor-pointer text-muted hover:text-gold"
                        onClick={() => fav.mutate({ itemId: it.id, favorite: it.favorite })}
                      >
                        <Star className={cn('h-4 w-4', it.favorite && 'fill-gold text-gold')} />
                      </button>
                    </TD>
                    <TD className="max-w-[280px]">
                      <ItemName name={it.name} quality={it.quality} icon={it.icon_url} sub={<span className="2xl:hidden">#{it.id} · {it.item_subclass ?? it.item_class}</span>} />
                    </TD>
                    <TD className="num hidden text-right text-xs text-muted 2xl:table-cell">{it.id}</TD>
                    <TD className="hidden text-xs text-text-2 2xl:table-cell">
                      {it.item_class}
                      {it.item_subclass && it.item_subclass !== it.item_class && <span className="text-muted"> / {it.item_subclass}</span>}
                    </TD>
                    <TD className="text-right">
                      <Money copper={it.stats.ask} />
                    </TD>
                    <TD className="text-right text-text-2">
                      <Money copper={it.stats.median} />
                    </TD>
                    <TD className="num text-right text-text-2">{formatNumber(it.stats.listed)}</TD>
                    <TD className="text-right">
                      <SalesCell vol={it.stats.vol24} sure={it.stats.sure24} commodity={it.stats.is_commodity} />
                    </TD>
                    <TD>
                      <LastSold t={it.stats.last_sold_t} price={it.stats.last_sold_p} />
                    </TD>
                    <TD className="text-right">
                      <Delta pct={it.stats.change24_pct} />
                    </TD>
                    <TD>
                      <Sparkline values={it.stats.spark_ask} />
                    </TD>
                    <TD>
                      <LiquidityBadge score={it.stats.liquidity} label={it.stats.liquidity_label} />
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
            <Pagination page={q.data.page} pages={q.data.pages} total={q.data.total} pageSize={pageSize} onPage={setPage} />
          </>
        )}
      </Card>
    </div>
  )
}
