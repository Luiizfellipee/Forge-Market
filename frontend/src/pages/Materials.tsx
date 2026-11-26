import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Bell, Boxes, Check, Gem, ListChecks, Pencil, Plus, Search, ShoppingCart, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { EmptyState, ErrorState, ItemName, ItemSearch, Money, MoneyInput, PageHeader, Pagination, SalesCell, TableSkeleton, useDebounced } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Checkbox, ConfirmDialog, Dialog, DialogContent, DialogFooter, Tabs, TabsContent, TabsList, TabsTrigger, Tip } from '@/components/ui/overlays'
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, Select, Table, TBody, TD, Textarea, TH, THead, TR } from '@/components/ui/primitives'
import { useAction, usePageSize, useSettings } from '@/hooks/queries'
import { api } from '@/lib/api'
import { formatNumber, relativeTime } from '@/lib/format'
import type { Page, PriceBlock, Profession } from '@/lib/types'
import { cn, PRICE_SOURCE_LABEL } from '@/lib/utils'

interface MaterialRow {
  item_id: number
  name: string
  icon_url: string | null
  quality: string | null
  item_class: string | null
  item_subclass: string | null
  is_custom: boolean
  recipes_using: number
  inventory_qty: number
  favorite: boolean
  tracked: boolean
  origin: string | null
  notes: string | null
  reference_price: number | null
  reference_price_label: string | null
  prices: PriceBlock
}

interface MaterialDetail {
  item: { id: number; name: string; icon_url: string | null; quality: string | null; is_custom: boolean }
  prices: PriceBlock
  profile: { manual_price_copper: number | null; reference_price_copper: number | null; reference_price_label: string | null; origin: string | null; notes: string | null; tracked: boolean } | null
  used_in: { recipe_id: number; name: string; profession: string; quantity: number }[]
  routes: { id: number; name: string }[]
  farm: { sessions: number; minutes: number; units: number; units_per_hour: number; buy_cost_per_farm_hour: number | null; sell_value_per_farm_hour: number | null; note: string } | null
  inventory: { id: number; character: string; quantity: number; acquisition_cost_copper: number | null }[]
}

// =================================================================== Catalog
function MaterialDialog({ itemId, open, onOpenChange }: { itemId: number | null; open: boolean; onOpenChange: (o: boolean) => void }) {
  const q = useQuery({ queryKey: ['material', itemId], queryFn: () => api.get<MaterialDetail>(`/materials/${itemId}`), enabled: !!itemId && open })
  const [manual, setManual] = useState<number | null>(null)
  const [origin, setOrigin] = useState('')
  const [notes, setNotes] = useState('')
  useEffect(() => {
    if (q.data) {
      setManual(q.data.profile?.manual_price_copper ?? null)
      setOrigin(q.data.profile?.origin ?? '')
      setNotes(q.data.profile?.notes ?? '')
    }
  }, [q.data])
  const save = useAction(() => api.put(`/materials/${itemId}`, { manual_price_copper: manual, origin: origin || null, notes: notes || null }), 'Material salvo')
  const m = q.data
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={m ? <ItemName name={m.item.name} quality={m.item.quality} icon={m.item.icon_url} size={28} /> : 'Material'} wide>
        {!m ? (
          <TableSkeleton rows={4} cols={3} />
        ) : (
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-2 text-sm">
                <PriceTile label="AH (menor)">
                  <Money copper={m.prices.ah_ask} />
                </PriceTile>
                <PriceTile label="AH (mediana)">
                  <Money copper={m.prices.ah_median} />
                </PriceTile>
                <PriceTile label="NPC vende por">
                  <Money copper={m.prices.vendor_price} />
                </PriceTile>
                <PriceTile label="NPC compra por">
                  <Money copper={m.prices.vendor_sell} />
                </PriceTile>
                <PriceTile label="Custo efetivo de compra" hint={PRICE_SOURCE_LABEL[m.prices.effective_buy_source]}>
                  <Money copper={m.prices.effective_buy} className="text-gold" />
                </PriceTile>
                <PriceTile label="Valor líquido de venda" hint={m.prices.effective_sell_channel === 'vendor' ? 'via NPC' : 'AH, após taxa'}>
                  <Money copper={m.prices.effective_sell_net} />
                </PriceTile>
              </div>
              {m.profile?.reference_price_copper !== null && m.profile?.reference_price_copper !== undefined && (
                <p className="rounded-md border border-border bg-surface-2 px-3 py-2 text-xs text-muted">
                  Preço de referência histórico: <Money copper={m.profile.reference_price_copper} /> — {m.profile.reference_price_label}. Não é usado nos cálculos.
                </p>
              )}
              <Field label="Preço manual de compra (sobrepõe o mercado quando ativado nas configurações)">
                <MoneyInput value={manual} onChange={setManual} placeholder="vazio = mercado" />
              </Field>
              <Field label="Origem (onde farmar/comprar)">
                <Input value={origin} onChange={(e) => setOrigin(e.target.value)} />
              </Field>
              <Field label="Observações">
                <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
              </Field>
              <Button onClick={() => save.mutate(undefined)} disabled={save.isPending}>
                Salvar
              </Button>
            </div>
            <div className="space-y-4">
              <div>
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">Comprar × farmar</h4>
                {m.farm ? (
                  <div className="space-y-1.5 rounded-md border border-border bg-surface-2 p-3 text-sm">
                    <p>
                      Rendimento registrado: <b className="num">{formatNumber(m.farm.units_per_hour, 1)}</b> un./hora em {m.farm.sessions} sessões ({formatNumber(m.farm.minutes)} min)
                    </p>
                    <p>
                      Comprar essa quantidade custaria <Money copper={m.farm.buy_cost_per_farm_hour} /> — cada hora de farm economiza esse valor.
                    </p>
                    <p>
                      Vendendo o que farmar em 1h: <Money copper={m.farm.sell_value_per_farm_hour} />
                    </p>
                    <p className="text-xs text-muted">{m.farm.note}</p>
                  </div>
                ) : (
                  <p className="text-sm text-muted">Registre atividades de farm com este material (Farm Planner) para comparar o valor do seu tempo com o preço de compra.</p>
                )}
              </div>
              <div>
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">Rotas</h4>
                {m.routes.length ? m.routes.map((r) => <Badge key={r.id} className="mr-1">{r.name}</Badge>) : <p className="text-sm text-muted">Nenhuma rota associada.</p>}
              </div>
              <div>
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">Receitas que usam ({m.used_in.length})</h4>
                <div className="max-h-56 space-y-1 overflow-y-auto">
                  {m.used_in.map((r) => (
                    <Link key={r.recipe_id} to={`/crafting?recipe=${r.recipe_id}`} className="flex justify-between rounded px-2 py-1 text-sm hover:bg-surface-2">
                      <span>{r.name}</span>
                      <span className="text-xs text-muted">
                        {r.profession} · ×{r.quantity}
                      </span>
                    </Link>
                  ))}
                </div>
              </div>
              <Link to={`/items/${m.item.id}`} className="text-xs text-gold hover:underline">
                Ver histórico de preços →
              </Link>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}

function PriceTile({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <div className="rounded-md border border-border bg-surface-2 px-3 py-2">
      <div className="text-[10px] uppercase tracking-wider text-muted">{label}</div>
      <div className="mt-0.5 font-medium">{children}</div>
      {hint && <div className="text-[10px] text-muted">{hint}</div>}
    </div>
  )
}

function NewMaterialDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const [mode, setMode] = useState<'existing' | 'custom'>('existing')
  const [item, setItem] = useState<{ id: number; name: string } | null>(null)
  const [name, setName] = useState('')
  const [price, setPrice] = useState<number | null>(null)
  const [origin, setOrigin] = useState('')
  const create = useAction(
    () => api.post('/materials', mode === 'existing' ? { item_id: item?.id, manual_price_copper: price, origin: origin || null } : { name, manual_price_copper: price, origin: origin || null }),
    'Material cadastrado',
  )
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Cadastrar material" description="Acompanhe um item do catálogo ou crie um material customizado (fora da API).">
        <div className="grid gap-3">
          <Select value={mode} onChange={(e) => setMode(e.target.value as 'existing' | 'custom')}>
            <option value="existing">Item existente no catálogo</option>
            <option value="custom">Material customizado</option>
          </Select>
          {mode === 'existing' ? (
            item ? (
              <div className="flex items-center justify-between rounded-md border border-border bg-surface-2 px-3 py-2 text-sm">
                {item.name}
                <Button variant="ghost" size="xs" onClick={() => setItem(null)}>
                  Trocar
                </Button>
              </div>
            ) : (
              <ItemSearch onSelect={(it) => setItem(it)} />
            )
          ) : (
            <Field label="Nome">
              <Input value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
          )}
          <Field label="Preço manual (opcional)">
            <MoneyInput value={price} onChange={setPrice} />
          </Field>
          <Field label="Origem (opcional)">
            <Input value={origin} onChange={(e) => setOrigin(e.target.value)} />
          </Field>
        </div>
        <DialogFooter>
          <Button
            disabled={create.isPending || (mode === 'existing' ? !item : !name.trim())}
            onClick={() => create.mutate(undefined, { onSuccess: () => { onOpenChange(false); setItem(null); setName(''); setPrice(null) } })}
          >
            Cadastrar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Catalog() {
  const [search, setSearch] = useState('')
  const debounced = useDebounced(search)
  const [scope, setScope] = useState('all')
  const [profession, setProfession] = useState('')
  const [sort, setSort] = useState('name')
  const [page, setPage] = useState(1)
  const [detail, setDetail] = useState<number | null>(null)
  const [newOpen, setNewOpen] = useState(false)
  const pageSize = usePageSize()
  useEffect(() => setPage(1), [debounced, scope, profession, sort])
  const profs = useQuery({ queryKey: ['professions'], queryFn: () => api.get<{ professions: Profession[] }>('/professions') })
  const q = useQuery({
    queryKey: ['materials', debounced, scope, profession, sort, page, pageSize],
    queryFn: () => api.get<Page<MaterialRow> & { buy_strategy: string }>('/materials', { search: debounced, scope, profession_id: profession, sort, order: sort === 'name' ? 'asc' : 'desc', page, page_size: pageSize }),
    placeholderData: keepPreviousData,
  })
  return (
    <>
      <Card className="mb-3 flex flex-wrap items-center gap-2 p-3">
        <div className="relative min-w-56 flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Buscar material…" className="pl-8" />
        </div>
        <Select value={scope} onChange={(e) => setScope(e.target.value)} aria-label="Escopo">
          <option value="all">Reagentes e acompanhados</option>
          <option value="tracked">Acompanhados</option>
          <option value="inventory">No inventário</option>
          <option value="favorites">Favoritos</option>
          <option value="custom">Customizados</option>
        </Select>
        <Select value={profession} onChange={(e) => setProfession(e.target.value)} aria-label="Profissão">
          <option value="">Qualquer profissão</option>
          {profs.data?.professions.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </Select>
        <Select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Ordenar">
          <option value="name">Nome</option>
          <option value="recipes">Mais usados em receitas</option>
          <option value="ask">Maior preço AH</option>
          <option value="vol24">Maior volume</option>
        </Select>
        <Button onClick={() => setNewOpen(true)}>
          <Plus /> Cadastrar
        </Button>
      </Card>
      <Card>
        {q.error ? (
          <ErrorState error={q.error} onRetry={q.refetch} />
        ) : q.isLoading ? (
          <TableSkeleton rows={10} cols={8} />
        ) : !q.data?.items.length ? (
          <EmptyState title="Nenhum material" />
        ) : (
          <>
            <Table>
              <THead>
                <TR className="hover:bg-transparent">
                  <TH>Item</TH>
                  <TH className="text-right">Preço AH</TH>
                  <TH className="text-right">Preço NPC</TH>
                  <TH className="text-right">
                    <Tip content="Custo para comprar e fabricar: o menor entre AH e NPC (ou o preço manual, se ativado).">
                      <span className="cursor-help">Preço efetivo</span>
                    </Tip>
                  </TH>
                  <TH className="text-right">
                    <Tip content="Quanto você recebe vendendo: o maior entre AH (após taxa) e o que o NPC paga.">
                      <span className="cursor-help">Venda líquida</span>
                    </Tip>
                  </TH>
                  <TH className="text-right">Disponível AH</TH>
                  <TH className="text-right">Vendas 24h</TH>
                  <TH className="text-right">Inventário</TH>
                  <TH className="text-right">Receitas</TH>
                  <TH>Origem</TH>
                </TR>
              </THead>
              <TBody>
                {q.data.items.map((m) => (
                  <TR key={m.item_id} className="cursor-pointer" onClick={() => setDetail(m.item_id)}>
                    <TD className="max-w-[260px]">
                      <ItemName name={m.name} quality={m.quality} icon={m.icon_url} sub={m.is_custom ? 'customizado' : m.item_subclass} />
                    </TD>
                    <TD className="text-right">
                      <Money copper={m.prices.ah_ask} />
                    </TD>
                    <TD className="text-right text-text-2">
                      <Money copper={m.prices.vendor_price} />
                    </TD>
                    <TD className="text-right">
                      <Money copper={m.prices.effective_buy} className="font-medium" />
                      <div className="text-[10px] text-muted">{PRICE_SOURCE_LABEL[m.prices.effective_buy_source]}</div>
                    </TD>
                    <TD className="text-right text-text-2">
                      <Money copper={m.prices.effective_sell_net} />
                    </TD>
                    <TD className="num text-right text-text-2">{formatNumber(m.prices.listed)}</TD>
                    <TD className="text-right">
                      <SalesCell vol={m.prices.vol24} sure={m.prices.sure24} commodity={m.prices.is_commodity} />
                    </TD>
                    <TD className="num text-right">{m.inventory_qty ? formatNumber(m.inventory_qty) : <span className="text-muted">—</span>}</TD>
                    <TD className="num text-right text-text-2">{m.recipes_using || '—'}</TD>
                    <TD className="max-w-[160px] truncate text-xs text-muted">{m.origin ?? ''}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
            <Pagination page={q.data.page} pages={q.data.pages} total={q.data.total} pageSize={pageSize} onPage={setPage} />
          </>
        )}
      </Card>
      <MaterialDialog itemId={detail} open={detail !== null} onOpenChange={(o) => !o && setDetail(null)} />
      <NewMaterialDialog open={newOpen} onOpenChange={setNewOpen} />
    </>
  )
}

// =================================================================== Inventory
interface InvRow {
  id: number
  item_id: number
  name: string
  icon_url: string | null
  quality: string | null
  character: string
  quantity: number
  acquisition_cost_copper: number | null
  notes: string | null
  historical_value: number | null
  replacement_value: number | null
  market_value: number | null
  updated_at: string | null
}

function InventoryDialog({ open, onOpenChange, row }: { open: boolean; onOpenChange: (o: boolean) => void; row?: InvRow }) {
  const { data: settings } = useSettings()
  const characters = (settings?.settings['profile.characters'] as string[]) ?? ['Principal']
  const [item, setItem] = useState<{ id: number; name: string } | null>(null)
  const [character, setCharacter] = useState(characters[0] ?? 'Principal')
  const [qty, setQty] = useState('')
  const [cost, setCost] = useState<number | null>(null)
  const [mode, setMode] = useState<'set' | 'add'>('add')
  useEffect(() => {
    if (open && row) {
      setItem({ id: row.item_id, name: row.name })
      setCharacter(row.character)
      setQty(String(row.quantity))
      setCost(row.acquisition_cost_copper)
      setMode('set')
    } else if (open) {
      setItem(null)
      setQty('')
      setCost(null)
      setMode('add')
    }
  }, [open, row])
  const save = useAction(
    () => (row ? api.put(`/inventory/${row.id}`, { quantity: Number(qty), acquisition_cost_copper: cost, character }) : api.post('/inventory', { item_id: item?.id, character, quantity: Number(qty), acquisition_cost_copper: cost, mode })),
    'Inventário atualizado',
  )
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={row ? 'Editar inventário' : 'Adicionar ao inventário'} description="O custo de aquisição é usado para o lucro sobre custo histórico — o material nunca é tratado como gratuito.">
        <div className="grid gap-3">
          {!row &&
            (item ? (
              <div className="flex items-center justify-between rounded-md border border-border bg-surface-2 px-3 py-2 text-sm">
                {item.name}
                <Button variant="ghost" size="xs" onClick={() => setItem(null)}>
                  Trocar
                </Button>
              </div>
            ) : (
              <ItemSearch onSelect={setItem} autoFocus />
            ))}
          <div className="grid grid-cols-2 gap-3">
            <Field label="Personagem">
              <Select value={character} onChange={(e) => setCharacter(e.target.value)}>
                {characters.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </Select>
            </Field>
            <Field label="Quantidade">
              <Input value={qty} inputMode="numeric" onChange={(e) => setQty(e.target.value.replace(/\D/g, ''))} />
            </Field>
          </div>
          {!row && (
            <Field label="Operação">
              <Select value={mode} onChange={(e) => setMode(e.target.value as 'set' | 'add')}>
                <option value="add">Somar à quantidade atual (custo médio ponderado)</option>
                <option value="set">Definir quantidade e custo</option>
              </Select>
            </Field>
          )}
          <Field label="Custo de aquisição por unidade" hint="Deixe vazio se desconhecido (farmado sem custo registrado).">
            <MoneyInput value={cost} onChange={setCost} />
          </Field>
        </div>
        <DialogFooter>
          <Button disabled={save.isPending || (!row && !item) || qty === ''} onClick={() => save.mutate(undefined, { onSuccess: () => onOpenChange(false) })}>
            Salvar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Inventory() {
  const [character, setCharacter] = useState('')
  const [dialog, setDialog] = useState<{ open: boolean; row?: InvRow }>({ open: false })
  const [del, setDel] = useState<InvRow | null>(null)
  const q = useQuery({
    queryKey: ['inventory', character],
    queryFn: () => api.get<{ items: InvRow[]; totals: Record<string, { value: number; unknown_rows: number }>; characters: string[] }>('/inventory', { character }),
  })
  const remove = useAction((id: number) => api.del(`/inventory/${id}`), 'Removido do inventário')
  const t = q.data?.totals
  return (
    <>
      <div className="mb-3 grid gap-3 sm:grid-cols-3">
        <Total label="Custo histórico" value={t?.historical_value} hint="Pelo custo de aquisição registrado" />
        <Total label="Custo de reposição" value={t?.replacement_value} hint="Quanto custaria comprar tudo de novo hoje" />
        <Total label="Valor de mercado" value={t?.market_value} hint="Quanto renderia vender hoje (líquido)" />
      </div>
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Select value={character} onChange={(e) => setCharacter(e.target.value)} className="h-8 text-xs" aria-label="Personagem">
              <option value="">Todos os personagens</option>
              {q.data?.characters.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </Select>
          </div>
          <Button size="sm" onClick={() => setDialog({ open: true })}>
            <Plus /> Adicionar
          </Button>
        </CardHeader>
        {q.isLoading ? (
          <TableSkeleton rows={5} cols={6} />
        ) : !q.data?.items.length ? (
          <EmptyState icon={<Boxes />} title="Inventário vazio" description="Registre seus materiais para que a calculadora separe custo histórico, reposição e desembolso." />
        ) : (
          <Table>
            <THead>
              <TR className="hover:bg-transparent">
                <TH>Item</TH>
                <TH>Personagem</TH>
                <TH className="text-right">Quantidade</TH>
                <TH className="text-right">Custo un. (aquisição)</TH>
                <TH className="text-right">Custo histórico</TH>
                <TH className="text-right">Reposição</TH>
                <TH className="text-right">Valor de mercado</TH>
                <TH>Atualizado</TH>
                <TH />
              </TR>
            </THead>
            <TBody>
              {q.data.items.map((i) => (
                <TR key={i.id}>
                  <TD>
                    <ItemName name={i.name} quality={i.quality} icon={i.icon_url} />
                  </TD>
                  <TD className="text-text-2">{i.character}</TD>
                  <TD className="num text-right font-medium">{formatNumber(i.quantity)}</TD>
                  <TD className="text-right">{i.acquisition_cost_copper === null ? <span className="text-xs text-muted">não informado</span> : <Money copper={i.acquisition_cost_copper} />}</TD>
                  <TD className="text-right">
                    <Money copper={i.historical_value} />
                  </TD>
                  <TD className="text-right">
                    <Money copper={i.replacement_value} />
                  </TD>
                  <TD className="text-right">
                    <Money copper={i.market_value} />
                  </TD>
                  <TD className="text-xs text-muted">{relativeTime(i.updated_at)}</TD>
                  <TD className="whitespace-nowrap text-right">
                    <Button variant="ghost" size="icon-sm" onClick={() => setDialog({ open: true, row: i })} aria-label="Editar">
                      <Pencil />
                    </Button>
                    <Button variant="ghost" size="icon-sm" onClick={() => setDel(i)} aria-label="Excluir">
                      <Trash2 />
                    </Button>
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
      <InventoryDialog open={dialog.open} row={dialog.row} onOpenChange={(o) => setDialog({ open: o })} />
      <ConfirmDialog
        open={!!del}
        onOpenChange={(o) => !o && setDel(null)}
        title="Remover do inventário?"
        description={`${del?.name} (${del?.character}) será removido.`}
        destructive
        confirmLabel="Remover"
        onConfirm={() => del && remove.mutate(del.id, { onSuccess: () => setDel(null) })}
      />
    </>
  )
}

function Total({ label, value, hint }: { label: string; value?: { value: number; unknown_rows: number }; hint: string }) {
  return (
    <Card className="px-4 py-3">
      <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">{label}</div>
      <div className="mt-1 text-xl font-semibold">
        <Money copper={value?.value ?? 0} />
      </div>
      <div className="text-xs text-muted">
        {hint}
        {value?.unknown_rows ? ` · ${value.unknown_rows} item(ns) sem valor` : ''}
      </div>
    </Card>
  )
}

// =================================================================== Shopping
interface ShoppingListT {
  id: number
  name: string
  notes: string | null
  is_archived: boolean
  estimated_cost: number
  unpriced_items: number
  items: { id: number; item_id: number; name: string; icon_url: string | null; quality: string | null; quantity: number; max_price_copper: number | null; purchased: boolean; unit_price: number | null; price_source: string; line_cost: number | null; above_max: boolean; listed: number | null }[]
}

function Shopping() {
  const q = useQuery({ queryKey: ['shopping-lists'], queryFn: () => api.get<{ lists: ShoppingListT[] }>('/shopping-lists') })
  const [newName, setNewName] = useState('')
  const [del, setDel] = useState<ShoppingListT | null>(null)
  const create = useAction((name: string) => api.post('/shopping-lists', { name }), 'Lista criada')
  const addItem = useAction(({ id, item }: { id: number; item: number }) => api.post(`/shopping-lists/${id}/items`, { item_id: item, quantity: 1 }))
  const patch = useAction(({ list, row, body }: { list: number; row: number; body: Record<string, unknown> }) => api.put(`/shopping-lists/${list}/items/${row}`, body))
  const removeRow = useAction(({ list, row }: { list: number; row: number }) => api.del(`/shopping-lists/${list}/items/${row}`))
  const removeList = useAction((id: number) => api.del(`/shopping-lists/${id}`), 'Lista excluída')
  return (
    <div className="space-y-4">
      <Card className="flex flex-wrap items-center gap-2 p-3">
        <Input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Nome da nova lista" className="max-w-xs" />
        <Button disabled={!newName.trim()} onClick={() => create.mutate(newName.trim(), { onSuccess: () => setNewName('') })}>
          <Plus /> Nova lista
        </Button>
        <span className="text-xs text-muted">Dica: na Crafting Calculator, “Lista de compras” gera a lista com os reagentes que faltam.</span>
      </Card>
      {q.isLoading && <TableSkeleton />}
      {q.data?.lists.length === 0 && (
        <Card>
          <EmptyState icon={<ShoppingCart />} title="Nenhuma lista de compras" />
        </Card>
      )}
      {q.data?.lists.map((l) => {
        const pending = l.items.filter((i) => !i.purchased).length
        return (
          <Card key={l.id}>
            <CardHeader>
              <div>
                <CardTitle>{l.name}</CardTitle>
                <CardDescription>
                  {pending} pendente(s) · custo estimado <Money copper={l.estimated_cost} />
                  {l.unpriced_items ? ` · ${l.unpriced_items} sem preço` : ''}
                </CardDescription>
              </div>
              <div className="flex items-center gap-2">
                <ItemSearch placeholder="Adicionar item…" className="w-60" onSelect={(it) => addItem.mutate({ id: l.id, item: it.id })} />
                <Button variant="ghost" size="icon-sm" onClick={() => setDel(l)} aria-label="Excluir lista">
                  <Trash2 />
                </Button>
              </div>
            </CardHeader>
            {l.items.length === 0 ? (
              <p className="px-5 pb-4 text-sm text-muted">Lista vazia.</p>
            ) : (
              <Table>
                <THead>
                  <TR className="hover:bg-transparent">
                    <TH className="w-8" />
                    <TH>Item</TH>
                    <TH className="text-right">Qtd.</TH>
                    <TH className="text-right">Preço un.</TH>
                    <TH>Origem</TH>
                    <TH className="text-right">Subtotal</TH>
                    <TH className="text-right">Disponível AH</TH>
                    <TH />
                  </TR>
                </THead>
                <TBody>
                  {l.items.map((i) => (
                    <TR key={i.id} className={cn(i.purchased && 'opacity-50')}>
                      <TD>
                        <Checkbox checked={i.purchased} onCheckedChange={(c) => patch.mutate({ list: l.id, row: i.id, body: { purchased: c === true } })} aria-label="Comprado" />
                      </TD>
                      <TD>
                        <ItemName name={i.name} quality={i.quality} icon={i.icon_url} size={22} />
                      </TD>
                      <TD className="text-right">
                        <Input
                          defaultValue={i.quantity}
                          className="ml-auto h-7 w-20 text-right num"
                          inputMode="numeric"
                          onBlur={(e) => {
                            const v = Number(e.target.value)
                            if (v > 0 && v !== i.quantity) patch.mutate({ list: l.id, row: i.id, body: { quantity: v } })
                          }}
                          aria-label="Quantidade"
                        />
                      </TD>
                      <TD className="text-right">
                        <Money copper={i.unit_price} />
                        {i.above_max && <Badge variant="loss" className="ml-1">acima do máx.</Badge>}
                      </TD>
                      <TD className="text-xs text-muted">{PRICE_SOURCE_LABEL[i.price_source]}</TD>
                      <TD className="text-right font-medium">
                        <Money copper={i.line_cost} />
                      </TD>
                      <TD className="num text-right text-text-2">{formatNumber(i.listed)}</TD>
                      <TD className="text-right">
                        <Button variant="ghost" size="icon-sm" onClick={() => removeRow.mutate({ list: l.id, row: i.id })} aria-label="Remover">
                          <Trash2 />
                        </Button>
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )}
          </Card>
        )
      })}
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title="Excluir lista?" description={`A lista "${del?.name}" será excluída.`} destructive confirmLabel="Excluir" onConfirm={() => del && removeList.mutate(del.id, { onSuccess: () => setDel(null) })} />
    </div>
  )
}

// =================================================================== Alerts
interface AlertT {
  id: number
  item_id: number
  name: string
  icon_url: string | null
  condition: 'below' | 'above'
  price_field: 'ask' | 'median'
  threshold_copper: number
  is_active: boolean
  triggered: boolean
  last_value_copper: number | null
  last_triggered_at: string | null
}

function Alerts() {
  const q = useQuery({ queryKey: ['alerts'], queryFn: () => api.get<{ alerts: AlertT[] }>('/alerts') })
  const [item, setItem] = useState<{ id: number; name: string } | null>(null)
  const [condition, setCondition] = useState<'below' | 'above'>('below')
  const [field, setField] = useState<'ask' | 'median'>('ask')
  const [threshold, setThreshold] = useState<number | null>(null)
  const create = useAction(() => api.post('/alerts', { item_id: item?.id, condition, price_field: field, threshold_copper: threshold }), 'Alerta criado')
  const toggle = useAction((a: AlertT) => api.put(`/alerts/${a.id}`, { item_id: a.item_id, condition: a.condition, price_field: a.price_field, threshold_copper: a.threshold_copper, is_active: !a.is_active }))
  const remove = useAction((id: number) => api.del(`/alerts/${id}`), 'Alerta removido')
  return (
    <div className="grid gap-4 lg:grid-cols-[340px_1fr]">
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Novo alerta</CardTitle>
            <CardDescription>Avaliado a cada novo snapshot do mercado</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="grid gap-3">
          {item ? (
            <div className="flex items-center justify-between rounded-md border border-border bg-surface-2 px-3 py-2 text-sm">
              {item.name}
              <Button variant="ghost" size="xs" onClick={() => setItem(null)}>
                Trocar
              </Button>
            </div>
          ) : (
            <ItemSearch onSelect={setItem} />
          )}
          <div className="grid grid-cols-2 gap-2">
            <Select value={condition} onChange={(e) => setCondition(e.target.value as 'below' | 'above')}>
              <option value="below">Abaixo de</option>
              <option value="above">Acima de</option>
            </Select>
            <Select value={field} onChange={(e) => setField(e.target.value as 'ask' | 'median')}>
              <option value="ask">Menor preço</option>
              <option value="median">Mediana</option>
            </Select>
          </div>
          <MoneyInput value={threshold} onChange={setThreshold} />
          <Button disabled={!item || threshold === null || create.isPending} onClick={() => create.mutate(undefined, { onSuccess: () => { setItem(null); setThreshold(null) } })}>
            <Bell /> Criar alerta
          </Button>
        </CardContent>
      </Card>
      <Card>
        {!q.data?.alerts.length ? (
          <EmptyState icon={<Bell />} title="Nenhum alerta" />
        ) : (
          <Table>
            <THead>
              <TR className="hover:bg-transparent">
                <TH>Item</TH>
                <TH>Condição</TH>
                <TH className="text-right">Valor atual</TH>
                <TH>Estado</TH>
                <TH />
              </TR>
            </THead>
            <TBody>
              {q.data.alerts.map((a) => (
                <TR key={a.id}>
                  <TD>
                    <Link to={`/items/${a.item_id}`}>
                      <ItemName name={a.name} icon={a.icon_url} size={22} />
                    </Link>
                  </TD>
                  <TD className="text-sm text-text-2">
                    {a.price_field === 'ask' ? 'Menor preço' : 'Mediana'} {a.condition === 'below' ? '≤' : '≥'} <Money copper={a.threshold_copper} />
                  </TD>
                  <TD className="text-right">
                    <Money copper={a.last_value_copper} />
                  </TD>
                  <TD>
                    {!a.is_active ? <Badge variant="outline">Pausado</Badge> : a.triggered ? <Badge variant="warn"><Check className="h-3 w-3" /> Disparado {a.last_triggered_at ? relativeTime(a.last_triggered_at) : ''}</Badge> : <Badge>Aguardando</Badge>}
                  </TD>
                  <TD className="whitespace-nowrap text-right">
                    <Button variant="ghost" size="xs" onClick={() => toggle.mutate(a)}>
                      {a.is_active ? 'Pausar' : 'Ativar'}
                    </Button>
                    <Button variant="ghost" size="icon-sm" onClick={() => remove.mutate(a.id)} aria-label="Excluir alerta">
                      <Trash2 />
                    </Button>
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
    </div>
  )
}

export default function Materials() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') ?? 'catalog'
  return (
    <div>
      <PageHeader icon={<Gem />} title="Materials" description="Catálogo de materiais, inventário pessoal, listas de compras e alertas de preço" />
      <Tabs value={tab} onValueChange={(t) => setParams({ tab: t }, { replace: true })}>
        <TabsList>
          <TabsTrigger value="catalog">
            <Gem /> Catálogo
          </TabsTrigger>
          <TabsTrigger value="inventory">
            <Boxes /> Inventário
          </TabsTrigger>
          <TabsTrigger value="shopping">
            <ListChecks /> Listas de compras
          </TabsTrigger>
          <TabsTrigger value="alerts">
            <Bell /> Alertas
          </TabsTrigger>
        </TabsList>
        <TabsContent value="catalog">
          <Catalog />
        </TabsContent>
        <TabsContent value="inventory">
          <Inventory />
        </TabsContent>
        <TabsContent value="shopping">
          <Shopping />
        </TabsContent>
        <TabsContent value="alerts">
          <Alerts />
        </TabsContent>
      </Tabs>
    </div>
  )
}
