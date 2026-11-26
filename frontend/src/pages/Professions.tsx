import { useQuery } from '@tanstack/react-query'
import { ChevronRight, Plus, ScrollText, Search } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState, ErrorState, ItemIcon, Money, PageHeader, Pct } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, Input, Skeleton } from '@/components/ui/primitives'
import { api } from '@/lib/api'
import { formatNumber } from '@/lib/format'
import type { Profession } from '@/lib/types'
import { RecipeFormDialog } from './RecipeForm'

export default function Professions() {
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ['professions'], queryFn: () => api.get<{ professions: Profession[]; market_key: string }>('/professions') })
  const [filter, setFilter] = useState('')
  const [formOpen, setFormOpen] = useState(false)
  if (error) return <ErrorState error={error} onRetry={refetch} />
  const list = (data?.professions ?? []).filter((p) => p.name.toLowerCase().includes(filter.toLowerCase()))
  return (
    <div>
      <PageHeader
        icon={<ScrollText />}
        title="Professions"
        description={`Profissões identificadas dinamicamente a partir das receitas da fonte${data ? ` · rentabilidade no mercado ${data.market_key}` : ''}`}
        actions={
          <>
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
              <Input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filtrar profissões" className="w-56 pl-8" />
            </div>
            <Button variant="secondary" onClick={() => setFormOpen(true)}>
              <Plus /> Receita manual
            </Button>
          </>
        }
      />
      {isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-48" />
          ))}
        </div>
      ) : !list.length ? (
        <Card>
          <EmptyState title="Nenhuma profissão" description="As receitas ainda não foram importadas. Verifique a sincronização em Settings." />
        </Card>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {list.map((p) => {
            const priced = p.profitable + p.losing
            const pct = priced ? (p.profitable / priced) * 100 : 0
            return (
              <Link key={p.id} to={`/professions/${p.id}`} className="group">
                <Card className="h-full p-4 transition-colors group-hover:border-border-strong">
                  <div className="flex items-start justify-between">
                    <div>
                      <h3 className="text-base font-semibold">{p.name}</h3>
                      <p className="text-xs text-muted">
                        {formatNumber(p.recipes)} receitas · {p.categories} categorias
                      </p>
                    </div>
                    <ChevronRight className="h-4 w-4 text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-gold" />
                  </div>
                  <div className="mt-4 grid grid-cols-3 gap-2 text-center">
                    <div className="rounded-md bg-surface-2 py-2">
                      <div className="num text-lg font-semibold text-profit">{p.profitable}</div>
                      <div className="text-[10px] uppercase tracking-wider text-muted">Lucrativas</div>
                    </div>
                    <div className="rounded-md bg-surface-2 py-2">
                      <div className="num text-lg font-semibold text-loss">{p.losing}</div>
                      <div className="text-[10px] uppercase tracking-wider text-muted">Prejuízo</div>
                    </div>
                    <div className="rounded-md bg-surface-2 py-2">
                      <div className="text-lg font-semibold">
                        <Pct value={p.avg_margin_pct} />
                      </div>
                      <div className="text-[10px] uppercase tracking-wider text-muted">Margem média</div>
                    </div>
                  </div>
                  <div className="mt-3 flex h-1.5 overflow-hidden rounded-full bg-surface-3" title={`${pct.toFixed(0)}% das receitas com preço completo são lucrativas`}>
                    <span className="h-full bg-profit" style={{ width: `${pct}%` }} />
                    <span className="h-full bg-loss/70" style={{ width: `${priced ? 100 - pct : 0}%` }} />
                  </div>
                  <div className="mt-3 space-y-1.5">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">Melhores produtos</div>
                    {p.top.length === 0 && <p className="text-xs text-muted">Nenhum produto lucrativo agora.</p>}
                    {p.top.map((t) => (
                      <div key={t.recipe_id} className="flex items-center justify-between gap-2 text-xs">
                        <span className="flex min-w-0 items-center gap-2">
                          <ItemIcon url={t.icon_url} size={18} />
                          <span className="truncate text-text-2">{t.name}</span>
                        </span>
                        <Money copper={t.profit_unit} colorize signed />
                      </div>
                    ))}
                  </div>
                </Card>
              </Link>
            )
          })}
        </div>
      )}
      <RecipeFormDialog open={formOpen} onOpenChange={setFormOpen} />
    </div>
  )
}
