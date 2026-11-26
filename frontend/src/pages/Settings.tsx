import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Database, Download, ExternalLink, FileSpreadsheet, Globe, Info, Palette, Plug, RefreshCw, Save, Settings as SettingsIcon, Store, Upload, Wallet } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { EmptyState, Money, MoneyInput, PageHeader, Pagination, TableSkeleton } from '@/components/common'
import { Button } from '@/components/ui/button'
import { ConfirmDialog, Switch, Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/overlays'
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, Label, Select, Table, TBody, TD, TH, THead, TR } from '@/components/ui/primitives'
import { useAction, useSettings, useStatus, useUpdateSettings } from '@/hooks/queries'
import { api, errorMessage } from '@/lib/api'
import { formatDateTime, formatNumber, relativeTime } from '@/lib/format'
import type { MarketInfo, Page } from '@/lib/types'
import { cn } from '@/lib/utils'

type S = Record<string, unknown>

function useDraft() {
  const { data } = useSettings()
  const [draft, setDraft] = useState<S>({})
  useEffect(() => {
    if (data) setDraft(data.settings)
  }, [data])
  const update = useUpdateSettings()
  const set = (k: string, v: unknown) => setDraft((d) => ({ ...d, [k]: v }))
  const dirty = data ? Object.keys(draft).filter((k) => JSON.stringify(draft[k]) !== JSON.stringify(data.settings[k])) : []
  const save = () => update.mutate(Object.fromEntries(dirty.map((k) => [k, draft[k]])))
  return { draft, set, dirty, save, saving: update.isPending }
}

function SaveBar({ dirty, save, saving }: { dirty: string[]; save: () => void; saving: boolean }) {
  return (
    <div className="mt-4 flex items-center justify-end gap-3">
      {dirty.length > 0 && <span className="text-xs text-warn">{dirty.length} alteração(ões) não salvas</span>}
      <Button onClick={save} disabled={!dirty.length || saving}>
        <Save /> Salvar
      </Button>
    </div>
  )
}

// =================================================================== Market
function MarketTab() {
  const markets = useQuery({ queryKey: ['markets'], queryFn: () => api.get<{ markets: MarketInfo[]; groups: { grp: number; name: string; confirmed: boolean }[] }>('/markets') })
  const cfg = useQuery({ queryKey: ['market-config'], queryFn: () => api.get<{ region: string; grp: number; faction: string; market_key: string; ah_fee_pct: number; validated: boolean }>('/market/config') })
  const [region, setRegion] = useState('us')
  const [grp, setGrp] = useState(1)
  const [faction, setFaction] = useState('horde')
  const [fee, setFee] = useState('5')
  useEffect(() => {
    if (cfg.data) {
      setRegion(cfg.data.region)
      setGrp(cfg.data.grp)
      setFaction(cfg.data.faction)
      setFee(String(cfg.data.ah_fee_pct))
    }
  }, [cfg.data])
  const qc = useQueryClient()
  const save = useMutation({
    mutationFn: () => api.put<{ market_key: string }>('/market/config', { region, grp, faction, ah_fee_pct: Number(fee.replace(',', '.')) }),
    onSuccess: (r) => {
      toast.success(`Mercado ativo: ${r.market_key}`)
      qc.invalidateQueries()
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const refresh = useAction(() => api.post('/markets/refresh'), 'Lista de mercados atualizada')
  const list = markets.data?.markets ?? []
  const regions = [...new Set(list.map((m) => m.region))]
  const groups = markets.data?.groups ?? []
  const target = list.find((m) => m.region === region && m.grp === grp && m.faction === faction)
  return (
    <div className="grid gap-4 xl:grid-cols-[380px_1fr]">
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Mercado ativo</CardTitle>
            <CardDescription>Validado contra a lista real de /api/markets</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="grid gap-3">
          <Field label="Região">
            <Select value={region} onChange={(e) => setRegion(e.target.value)}>
              {regions.map((r) => (
                <option key={r} value={r}>
                  {r.toUpperCase()}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Ruleset (grupo)" hint="Grupos 4 e 5: rótulos inferidos pela comunidade, não confirmados pela Blizzard.">
            <Select value={grp} onChange={(e) => setGrp(Number(e.target.value))}>
              {groups.map((g) => (
                <option key={g.grp} value={g.grp}>
                  {g.grp} · {g.name}
                  {g.confirmed ? '' : ' (inferido)'}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Facção">
            <Select value={faction} onChange={(e) => setFaction(e.target.value)}>
              <option value="alliance">Alliance</option>
              <option value="horde">Horde</option>
              <option value="neutral">Blackwater (neutro)</option>
            </Select>
          </Field>
          <Field label="Taxa do AH (%)" hint="Aplicada sobre vendas no AH. Ajuste conforme a casa (ex.: casas neutras costumam cobrar mais).">
            <Input value={fee} inputMode="decimal" onChange={(e) => setFee(e.target.value.replace(/[^0-9.,]/g, ''))} />
          </Field>
          <div className="rounded-md border border-border bg-surface-2 px-3 py-2 text-xs">
            {target ? (
              <>
                Chave: <b className="num">{target.key}</b> · {target.name}
                <br />
                {target.has_data ? (
                  <>
                    {formatNumber(target.listings)} anúncios · snapshot {relativeTime(target.snapshot_t)}
                  </>
                ) : (
                  <span className="text-warn">Este mercado está sem anúncios na fonte.</span>
                )}
              </>
            ) : (
              <span className="text-loss">Combinação não encontrada na lista de mercados.</span>
            )}
          </div>
          <div className="flex gap-2">
            <Button onClick={() => save.mutate()} disabled={!target || save.isPending}>
              <Save /> Aplicar
            </Button>
            <Button variant="secondary" onClick={() => refresh.mutate(undefined)} disabled={refresh.isPending}>
              <RefreshCw /> Atualizar lista
            </Button>
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Mercados descobertos ({list.length})</CardTitle>
            <CardDescription>Clique para selecionar · chave = região-ruleset-casa; o ruleset efetivo vem do campo grp</CardDescription>
          </div>
        </CardHeader>
        {markets.isLoading ? (
          <TableSkeleton rows={8} cols={6} />
        ) : !list.length ? (
          <EmptyState title="Nenhum mercado carregado" description="Clique em Atualizar lista. Requer acesso à internet." />
        ) : (
          <div className="max-h-[520px] overflow-y-auto">
            <Table>
              <THead>
                <TR className="hover:bg-transparent">
                  <TH>Chave</TH>
                  <TH>Ruleset</TH>
                  <TH>Facção</TH>
                  <TH className="text-right">Anúncios</TH>
                  <TH className="text-right">Itens</TH>
                  <TH className="text-right">Negociado 24h</TH>
                  <TH>Snapshot</TH>
                </TR>
              </THead>
              <TBody>
                {list.map((m) => (
                  <TR
                    key={m.key}
                    className={cn('cursor-pointer', m.key === cfg.data?.market_key && 'bg-gold-soft hover:bg-gold-soft', !m.has_data && 'opacity-50')}
                    onClick={() => {
                      setRegion(m.region)
                      setGrp(m.grp)
                      setFaction(m.faction)
                    }}
                  >
                    <TD className="num font-medium">{m.key}</TD>
                    <TD>
                      {m.group_name}
                      {!m.group_confirmed && <span className="text-warn">*</span>}
                    </TD>
                    <TD>{m.faction_name}</TD>
                    <TD className="num text-right">{formatNumber(m.listings)}</TD>
                    <TD className="num text-right">{formatNumber(m.items)}</TD>
                    <TD className="text-right">
                      <Money copper={m.traded} compact />
                    </TD>
                    <TD className="text-xs text-muted">{m.snapshot_t ? relativeTime(m.snapshot_t) : '—'}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </div>
        )}
      </Card>
    </div>
  )
}

// =================================================================== Pricing
function PricingTab() {
  const { draft, set, dirty, save, saving } = useDraft()
  return (
    <Card className="max-w-3xl">
      <CardHeader>
        <div>
          <CardTitle>Estratégia de precificação</CardTitle>
          <CardDescription>Compra e venda usam regras diferentes: comprar pelo canal mais barato (AH ou NPC) e vender pelo canal de maior receita líquida.</CardDescription>
        </div>
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-2">
        <Field label="Preço de compra dos materiais">
          <Select value={String(draft['pricing.buy_strategy'] ?? 'ask')} onChange={(e) => set('pricing.buy_strategy', e.target.value)}>
            <option value="ask">Menor preço anunciado</option>
            <option value="median">Mediana dos anúncios</option>
          </Select>
        </Field>
        <Field label="Preço de venda dos produtos">
          <Select value={String(draft['pricing.sell_strategy'] ?? 'ask')} onChange={(e) => set('pricing.sell_strategy', e.target.value)}>
            <option value="ask">Menor preço anunciado</option>
            <option value="median">Mediana dos anúncios</option>
          </Select>
        </Field>
        <Field label="Undercut ao vender pelo menor preço" hint="Quantos cobres abaixo do menor anúncio você costuma anunciar.">
          <MoneyInput value={Number(draft['pricing.undercut_copper'] ?? 0)} onChange={(v) => set('pricing.undercut_copper', v ?? 0)} />
        </Field>
        <Field label="Custo adicional por craft" hint="Ex.: depósito do AH. Somado ao custo de toda receita.">
          <MoneyInput value={Number(draft['pricing.additional_cost_per_craft'] ?? 0)} onChange={(v) => set('pricing.additional_cost_per_craft', v ?? 0)} />
        </Field>
        <Field label="Margem mínima para oportunidades (%)">
          <Input value={String(draft['pricing.min_margin_pct'] ?? '')} inputMode="decimal" onChange={(e) => set('pricing.min_margin_pct', Number(e.target.value.replace(',', '.')) || 0)} />
        </Field>
        <Field label="Fatia do volume diário que você consegue vender (%)" hint="Usada no lucro potencial diário estimado.">
          <Input value={String(draft['pricing.market_share_pct'] ?? '')} inputMode="decimal" onChange={(e) => set('pricing.market_share_pct', Number(e.target.value.replace(',', '.')) || 1)} />
        </Field>
        <div className="flex items-center justify-between rounded-md border border-border bg-surface-2 px-3 py-2 sm:col-span-2">
          <div>
            <Label>Usar preços manuais dos materiais</Label>
            <p className="text-[11px] text-muted">Quando definido em Materials, o preço manual substitui o mercado na compra.</p>
          </div>
          <Switch checked={Boolean(draft['pricing.use_manual_prices'])} onCheckedChange={(v) => set('pricing.use_manual_prices', v)} />
        </div>
      </CardContent>
      <div className="px-5 pb-5">
        <SaveBar dirty={dirty} save={save} saving={saving} />
      </div>
    </Card>
  )
}

// =================================================================== Sync
interface LogRow {
  id: number
  kind: string
  status: string
  message: string | null
  market_key: string | null
  items_count: number | null
  started_at: string
  details: Record<string, unknown> | null
}
function SyncTab() {
  const { draft, set, dirty, save, saving } = useDraft()
  const { data: status } = useStatus()
  const [page, setPage] = useState(1)
  const [kind, setKind] = useState('')
  const logs = useQuery({ queryKey: ['sync-logs', page, kind], queryFn: () => api.get<Page<LogRow>>('/sync/logs', { page, page_size: 20, kind }) })
  const sync = useAction(() => api.post<{ status: string; message?: string }>('/market/sync'), (r) => (r.status === 'success' ? 'Snapshot carregado' : r.status === 'up_to_date' ? 'Já atualizado' : r.message ?? r.status))
  const recipes = useAction(() => api.post<{ status: string; created?: number; updated?: number }>('/recipes/sync?force=true'), (r) => (r.status === 'success' ? `Receitas: ${r.created ?? 0} novas, ${r.updated ?? 0} atualizadas` : 'Falha ao importar receitas'))
  const recompute = useAction(() => api.post<{ recipes: number; seconds: number }>('/crafting/recompute'), (r) => `${r.recipes} receitas recalculadas em ${r.seconds}s`)
  const sync_ = status?.sync
  return (
    <div className="grid gap-4 xl:grid-cols-[380px_1fr]">
      <div className="grid content-start gap-4">
        <Card>
          <CardHeader>
            <CardTitle>Estado</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5 text-sm">
            <Row k="WebSocket" v={<Badge variant={sync_?.ws === 'connected' ? 'profit' : 'warn'}>{sync_?.ws ?? '—'}</Badge>} />
            <Row k="Reconexões" v={sync_?.ws_reconnects ?? 0} />
            <Row k="Próximo snapshot esperado" v={sync_?.next_expected_t ? formatDateTime(sync_.next_expected_t) : '—'} />
            <Row k="Último snapshot" v={status?.snapshot.t ? `${formatDateTime(status.snapshot.t)} (${relativeTime(status.snapshot.t)})` : '—'} />
            <Row k="Snapshots armazenados" v={formatNumber(status?.counts.snapshots)} />
            <Row k="Itens no catálogo" v={formatNumber(status?.counts.items)} />
            <Row k="Receitas ativas" v={formatNumber(status?.counts.recipes)} />
            {sync_?.ws_error && <p className="text-xs text-warn">{sync_.ws_error}</p>}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <div>
              <CardTitle>Ações</CardTitle>
              <CardDescription>O mercado só é baixado quando há snapshot novo (≤ 1×/hora).</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="grid gap-2">
            <Button variant="secondary" onClick={() => sync.mutate(undefined)} disabled={sync.isPending}>
              <RefreshCw className={cn(sync.isPending && 'animate-spin')} /> Atualizar mercado agora
            </Button>
            <Button variant="secondary" onClick={() => recipes.mutate(undefined)} disabled={recipes.isPending}>
              <Download /> Reimportar receitas (dados semanais)
            </Button>
            <Button variant="secondary" onClick={() => recompute.mutate(undefined)} disabled={recompute.isPending}>
              <Wallet /> Recalcular rentabilidade
            </Button>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Preferências</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3">
            <div className="flex items-center justify-between">
              <Label>Atualização automática (WebSocket + fallback)</Label>
              <Switch checked={Boolean(draft['sync.auto_update'])} onCheckedChange={(v) => set('sync.auto_update', v)} />
            </div>
            <Field label="Retenção de snapshots completos (dias)" hint="Rollups diários são mantidos para sempre.">
              <Input value={String(draft['sync.retention_days'] ?? '')} inputMode="numeric" onChange={(e) => set('sync.retention_days', Number(e.target.value.replace(/\D/g, '')) || 1)} />
            </Field>
            <Field label="Considerar desatualizado após (min)">
              <Input value={String(draft['sync.stale_after_minutes'] ?? '')} inputMode="numeric" onChange={(e) => set('sync.stale_after_minutes', Number(e.target.value.replace(/\D/g, '')) || 30)} />
            </Field>
            <SaveBar dirty={dirty} save={save} saving={saving} />
          </CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Registro de sincronização</CardTitle>
            <CardDescription>Falhas são registradas; os últimos dados válidos são preservados.</CardDescription>
          </div>
          <Select value={kind} onChange={(e) => { setKind(e.target.value); setPage(1) }} className="h-8 text-xs" aria-label="Tipo">
            <option value="">Todos</option>
            <option value="overview">Mercado</option>
            <option value="markets">Lista de mercados</option>
            <option value="recipes">Receitas</option>
            <option value="history">Histórico</option>
            <option value="import">Importação</option>
            <option value="backup">Backup</option>
            <option value="restore">Restauração</option>
          </Select>
        </CardHeader>
        {logs.isLoading ? (
          <TableSkeleton rows={8} cols={4} />
        ) : !logs.data?.items.length ? (
          <EmptyState title="Sem registros" />
        ) : (
          <>
            <Table>
              <THead>
                <TR className="hover:bg-transparent">
                  <TH>Quando</TH>
                  <TH>Tipo</TH>
                  <TH>Status</TH>
                  <TH>Mensagem</TH>
                  <TH className="text-right">Itens</TH>
                </TR>
              </THead>
              <TBody>
                {logs.data.items.map((l) => (
                  <TR key={l.id}>
                    <TD className="whitespace-nowrap text-xs text-text-2">{formatDateTime(l.started_at)}</TD>
                    <TD className="text-xs">{l.kind}</TD>
                    <TD>
                      <Badge variant={l.status === 'success' ? 'profit' : l.status === 'error' ? 'loss' : 'outline'}>{l.status}</Badge>
                    </TD>
                    <TD className="max-w-md text-xs text-text-2">{l.message}</TD>
                    <TD className="num text-right text-xs">{formatNumber(l.items_count)}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
            <Pagination page={logs.data.page} pages={logs.data.pages} total={logs.data.total} pageSize={20} onPage={setPage} />
          </>
        )}
      </Card>
    </div>
  )
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="text-text-2">{k}</span>
      <span className="text-right">{v}</span>
    </div>
  )
}

// =================================================================== Appearance & profile
function AppearanceTab() {
  const { draft, set, dirty, save, saving } = useDraft()
  const chars = (draft['profile.characters'] as string[]) ?? []
  const [newChar, setNewChar] = useState('')
  return (
    <div className="grid max-w-4xl gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle>Aparência e exibição</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3">
          <Field label="Tema">
            <Select value={String(draft['display.theme'] ?? 'dark')} onChange={(e) => set('display.theme', e.target.value)}>
              <option value="dark">Escuro</option>
              <option value="light">Claro</option>
              <option value="system">Seguir o sistema</option>
            </Select>
          </Field>
          <Field label="Formato de valores">
            <Select value={String(draft['display.money_format'] ?? 'gsc')} onChange={(e) => set('display.money_format', e.target.value)}>
              <option value="gsc">Ouro, prata e cobre (12g 34s 56c)</option>
              <option value="gold">Ouro decimal (12,3456g)</option>
            </Select>
          </Field>
          <Field label="Itens por página nas tabelas">
            <Select value={String(draft['display.page_size'] ?? 50)} onChange={(e) => set('display.page_size', Number(e.target.value))}>
              {[25, 50, 100, 200].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex items-center justify-between">
            <Label>Tabelas compactas</Label>
            <Switch checked={Boolean(draft['display.compact_tables'])} onCheckedChange={(v) => set('display.compact_tables', v)} />
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Perfil local</CardTitle>
            <CardDescription>Sem login: dados ficam apenas neste computador.</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="grid gap-3">
          <Field label="Nome do jogador">
            <Input value={String(draft['profile.name'] ?? '')} onChange={(e) => set('profile.name', e.target.value)} maxLength={64} />
          </Field>
          <Field label="Personagens (para inventário e cooldowns)">
            <div className="flex flex-wrap gap-1.5">
              {chars.map((c) => (
                <Badge key={c} className="gap-1.5">
                  {c}
                  {chars.length > 1 && (
                    <button className="cursor-pointer text-muted hover:text-loss" onClick={() => set('profile.characters', chars.filter((x) => x !== c))} aria-label={`Remover ${c}`}>
                      ×
                    </button>
                  )}
                </Badge>
              ))}
            </div>
            <div className="flex gap-2">
              <Input value={newChar} onChange={(e) => setNewChar(e.target.value)} placeholder="Novo personagem" maxLength={64} />
              <Button
                variant="secondary"
                disabled={!newChar.trim() || chars.includes(newChar.trim())}
                onClick={() => {
                  set('profile.characters', [...chars, newChar.trim()])
                  setNewChar('')
                }}
              >
                Adicionar
              </Button>
            </div>
          </Field>
        </CardContent>
      </Card>
      <div className="lg:col-span-2">
        <SaveBar dirty={dirty} save={save} saving={saving} />
      </div>
    </div>
  )
}

// =================================================================== Backup
function BackupTab() {
  const files = useQuery({ queryKey: ['backup-files'], queryFn: () => api.get<{ files: { name: string; size: number; modified: string; kind: string }[]; directory: string }>('/backup/files') })
  const snapshot = useAction(() => api.post<{ json: string; dump?: string; dump_error?: string }>('/backup/snapshot'), (r) => `Backup salvo: ${r.json}${r.dump ? ` e ${r.dump}` : ''}`)
  const inputRef = useRef<HTMLInputElement>(null)
  const [pending, setPending] = useState<File | null>(null)
  const qc = useQueryClient()
  const restore = useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData()
      fd.append('file', file)
      return api.post<{ kind: string; safety_backup: string; counts?: Record<string, number> }>('/restore', fd, { headers: { 'X-Forge-Confirm': 'yes' } })
    },
    onSuccess: (r) => {
      toast.success('Restauração concluída', { description: `Backup de segurança criado antes: ${r.safety_backup}` })
      qc.invalidateQueries()
      setPending(null)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Exportar</CardTitle>
            <CardDescription>Dados de mercado podem ser baixados de novo; seus dados pessoais não.</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="grid gap-3">
          <a href="/api/backup?format=json" download>
            <Button variant="secondary" className="w-full justify-start">
              <Download /> Exportar dados pessoais (JSON)
            </Button>
          </a>
          <p className="-mt-1 text-xs text-muted">Configurações, favoritos, inventário, listas, materiais, alertas, farm, metas, cooldowns, receitas manuais. Com checksum SHA-256.</p>
          <a href="/api/backup?format=dump" download>
            <Button variant="secondary" className="w-full justify-start">
              <Database /> Backup completo do banco (pg_dump)
            </Button>
          </a>
          <Button variant="secondary" className="justify-start" onClick={() => snapshot.mutate(undefined)} disabled={snapshot.isPending}>
            <Save /> Salvar backup no volume do Docker
          </Button>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Restaurar</CardTitle>
            <CardDescription>Aceita o JSON de dados pessoais ou um .dump completo. Um backup de segurança é criado automaticamente antes.</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="grid gap-3">
          <input
            ref={inputRef}
            type="file"
            accept=".json,.dump,application/json"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) setPending(f)
              e.target.value = ''
            }}
          />
          <Button variant="outline" onClick={() => inputRef.current?.click()} disabled={restore.isPending}>
            <Upload /> Selecionar arquivo de backup
          </Button>
          {restore.isPending && <p className="text-sm text-warn">Restaurando… não feche a aplicação.</p>}
        </CardContent>
      </Card>
      <Card className="xl:col-span-2">
        <CardHeader>
          <div>
            <CardTitle>Backups no volume</CardTitle>
            <CardDescription>{files.data?.directory} (volume Docker persistente forge_backups)</CardDescription>
          </div>
        </CardHeader>
        {!files.data?.files.length ? (
          <EmptyState title="Nenhum backup salvo" />
        ) : (
          <Table>
            <THead>
              <TR className="hover:bg-transparent">
                <TH>Arquivo</TH>
                <TH>Tipo</TH>
                <TH className="text-right">Tamanho</TH>
                <TH>Data</TH>
              </TR>
            </THead>
            <TBody>
              {files.data.files.map((f) => (
                <TR key={f.name}>
                  <TD className="num text-xs">{f.name}</TD>
                  <TD>
                    <Badge variant={f.kind === 'json' ? 'info' : 'gold'}>{f.kind}</Badge>
                  </TD>
                  <TD className="num text-right text-xs">{(f.size / 1024).toLocaleString('pt-BR', { maximumFractionDigits: 0 })} KB</TD>
                  <TD className="text-xs text-text-2">{formatDateTime(f.modified)}</TD>
                </TR>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
      <ConfirmDialog
        open={!!pending}
        onOpenChange={(o) => !o && setPending(null)}
        title="Restaurar backup?"
        description={
          <>
            Os dados atuais serão substituídos pelo conteúdo de <b>{pending?.name}</b>. Um backup de segurança será criado antes da restauração.
          </>
        }
        destructive
        confirmLabel="Restaurar"
        busy={restore.isPending}
        onConfirm={() => pending && restore.mutate(pending)}
      />
    </div>
  )
}

// =================================================================== Import
interface ImportReport {
  created: Record<string, number>
  updated: Record<string, number>
  unchanged: Record<string, number>
  unmatched: string[]
  warnings: string[]
  sheets: string[]
}
function ImportTab() {
  const status = useQuery({ queryKey: ['import-status'], queryFn: () => api.get<{ project_file_available: boolean; project_file: string; last_import: { status: string; message: string; at: string; details: ImportReport | null } | null }>('/import/status') })
  const [report, setReport] = useState<ImportReport | null>(null)
  const qc = useQueryClient()
  const onDone = (r: { report: ImportReport }) => {
    setReport(r.report)
    toast.success('Planilha importada')
    qc.invalidateQueries()
  }
  const fromProject = useMutation({ mutationFn: () => api.post<{ report: ImportReport }>('/import/spreadsheet/project'), onSuccess: onDone, onError: (e) => toast.error(errorMessage(e)) })
  const upload = useMutation({
    mutationFn: (f: File) => {
      const fd = new FormData()
      fd.append('file', f)
      return api.post<{ report: ImportReport }>('/import/spreadsheet', fd)
    },
    onSuccess: onDone,
    onError: (e) => toast.error(errorMessage(e)),
  })
  const inputRef = useRef<HTMLInputElement>(null)
  const shown = report ?? status.data?.last_import?.details ?? null
  const labels: Record<string, string> = { tasks: 'Tarefas', routes: 'Rotas', goals: 'Metas', cooldowns: 'Cooldowns', materials: 'Materiais', route_materials: 'Materiais de rota', settings: 'Configurações' }
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Planilha de farm (.xlsx)</CardTitle>
            <CardDescription>Importa Checklist, Rentabilidade e Materiais. Idempotente: repetir não duplica registros e não sobrescreve suas edições.</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="grid gap-3 text-sm">
          <ul className="list-disc space-y-1 pl-5 text-xs text-text-2">
            <li>Rotas, tarefas, metas, cooldowns, origens e observações são preservados.</li>
            <li>Fórmulas antigas não viram regras — o motor financeiro do app recalcula tudo.</li>
            <li>Preços antigos ficam como referência histórica datada, nunca como preço atual.</li>
          </ul>
          <Button variant="secondary" onClick={() => fromProject.mutate()} disabled={!status.data?.project_file_available || fromProject.isPending}>
            <FileSpreadsheet /> Importar arquivo da pasta do projeto
          </Button>
          {!status.data?.project_file_available && <p className="text-xs text-muted">Arquivo não encontrado na raiz do projeto — selecione-o manualmente.</p>}
          <input
            ref={inputRef}
            type="file"
            accept=".xlsx"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) upload.mutate(f)
              e.target.value = ''
            }}
          />
          <Button variant="outline" onClick={() => inputRef.current?.click()} disabled={upload.isPending}>
            <Upload /> Selecionar planilha (.xlsx)
          </Button>
          {status.data?.last_import && (
            <p className="text-xs text-muted">
              Última importação: {status.data.last_import.status} · {formatDateTime(status.data.last_import.at)} — {status.data.last_import.message}
            </p>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Relatório</CardTitle>
        </CardHeader>
        <CardContent>
          {!shown ? (
            <p className="text-sm text-muted">Nenhuma importação ainda.</p>
          ) : (
            <div className="space-y-3 text-sm">
              <div className="grid grid-cols-3 gap-2 text-xs">
                {(['created', 'updated', 'unchanged'] as const).map((k) => (
                  <div key={k} className="rounded-md border border-border bg-surface-2 p-2">
                    <div className="mb-1 font-semibold uppercase tracking-wider text-muted">{k === 'created' ? 'Criados' : k === 'updated' ? 'Atualizados' : 'Sem mudança'}</div>
                    {Object.entries(shown[k] ?? {}).map(([e, n]) => (
                      <div key={e} className="flex justify-between">
                        <span>{labels[e] ?? e}</span>
                        <span className="num">{n}</span>
                      </div>
                    ))}
                    {!Object.keys(shown[k] ?? {}).length && <span className="text-muted">—</span>}
                  </div>
                ))}
              </div>
              {shown.unmatched.length > 0 && (
                <div>
                  <div className="text-xs font-semibold text-warn">Não encontrados no catálogo</div>
                  <ul className="list-disc pl-5 text-xs text-text-2">{shown.unmatched.map((u) => <li key={u}>{u}</li>)}</ul>
                </div>
              )}
              {shown.warnings.length > 0 && (
                <div>
                  <div className="text-xs font-semibold text-muted">Avisos</div>
                  <ul className="list-disc pl-5 text-xs text-text-2">{shown.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
                </div>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

// =================================================================== Integrations
function IntegrationsTab() {
  const st = useQuery({ queryKey: ['blizzard-status'], queryFn: () => api.get<{ configured: boolean; region: string; namespace: string; locale: string }>('/integrations/blizzard/status') })
  const test = useAction(() => api.post('/integrations/blizzard/test'), 'Credenciais válidas: token OAuth obtido')
  const [itemId, setItemId] = useState('')
  const [ns, setNs] = useState('')
  const lookup = useMutation({ mutationFn: () => api.get<Record<string, unknown>>(`/integrations/blizzard/item/${itemId}`, { namespace: ns || undefined }), onError: (e) => toast.error(errorMessage(e)) })
  return (
    <Card className="max-w-3xl">
      <CardHeader>
        <div>
          <CardTitle>Blizzard Battle.net API (opcional)</CardTitle>
          <CardDescription>Fonte secundária para validação. O app funciona sem ela. Credenciais ficam apenas no arquivo .env do backend.</CardDescription>
        </div>
        <Badge variant={st.data?.configured ? 'profit' : 'outline'}>{st.data?.configured ? 'Configurada' : 'Não configurada'}</Badge>
      </CardHeader>
      <CardContent className="grid gap-3 text-sm">
        {!st.data?.configured && (
          <p className="rounded-md border border-border bg-surface-2 px-3 py-2 text-xs text-text-2">
            Para ativar: crie um client em develop.battle.net, preencha BLIZZARD_CLIENT_ID e BLIZZARD_CLIENT_SECRET no arquivo <code>.env</code> e reinicie com stop.bat / start.bat.
          </p>
        )}
        <div className="text-xs text-muted">
          Região: {st.data?.region} · namespace padrão: {st.data?.namespace} · locale: {st.data?.locale}
        </div>
        <Button variant="secondary" className="w-fit" disabled={!st.data?.configured || test.isPending} onClick={() => test.mutate(undefined)}>
          <Plug /> Testar credenciais
        </Button>
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Validar item (ID)">
            <Input value={itemId} onChange={(e) => setItemId(e.target.value.replace(/\D/g, ''))} className="w-32" />
          </Field>
          <Field label="Namespace (opcional)">
            <Input value={ns} onChange={(e) => setNs(e.target.value)} placeholder={st.data?.namespace} className="w-52" />
          </Field>
          <Button variant="secondary" disabled={!st.data?.configured || !itemId || lookup.isPending} onClick={() => lookup.mutate()}>
            Consultar
          </Button>
        </div>
        {lookup.data && <pre className="overflow-x-auto rounded-md border border-border bg-surface-2 p-3 text-xs">{JSON.stringify(lookup.data, null, 2)}</pre>}
      </CardContent>
    </Card>
  )
}

// =================================================================== About
function AboutTab() {
  const q = useQuery({ queryKey: ['about'], queryFn: () => api.get<{ app: { name: string; version: string }; sources: { name: string; url: string; docs?: string; role: string; attribution?: string; configured?: boolean }[]; notes: string[] }>('/about') })
  return (
    <div className="grid max-w-4xl gap-4">
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Fontes de dados e atribuição</CardTitle>
            <CardDescription>
              {q.data?.app.name} v{q.data?.app.version}
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent className="grid gap-3">
          {q.data?.sources.map((s) => (
            <div key={s.name} className="rounded-md border border-border bg-surface-2 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <a href={s.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 font-medium text-gold hover:underline">
                  {s.name} <ExternalLink className="h-3.5 w-3.5" />
                </a>
                {s.docs && (
                  <a href={s.docs} target="_blank" rel="noreferrer" className="text-xs text-text-2 hover:text-gold">
                    Documentação
                  </a>
                )}
              </div>
              <p className="mt-1 text-sm text-text-2">{s.role}</p>
              {s.attribution && <p className="mt-1 text-xs text-muted">{s.attribution}</p>}
            </div>
          ))}
          <ul className="list-disc space-y-1 pl-5 text-xs text-text-2">{q.data?.notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Como os indicadores são calculados</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm text-text-2">
          <p>
            <b className="text-text">Valores</b> são armazenados em cobre (inteiros): 1g = 100s = 10.000c.
          </p>
          <p>
            <b className="text-text">Lucro</b> = receita líquida (preço × quantidade − taxa do AH) − custo dos materiais a preço de reposição − custos adicionais. <b className="text-text">Margem</b> = lucro ÷ receita líquida.{' '}
            <b className="text-text">ROI</b> = lucro ÷ custo.
          </p>
          <p>
            <b className="text-text">Liquidez (0–100)</b> = 40% volume (log de vendas 24h, satura em 100) + 20% oferta (dias de estoque no AH) + 20% recência da última venda + 20% confiança dos dados (horas comparadas;
            não-commodities pesam 60%). É uma heurística, não uma estimativa estatística.
          </p>
          <p>
            <b className="text-text">Potencial diário</b> = lucro unitário × (vendas 24h × fatia configurada), limitado pelo cooldown da receita. <b className="text-text">Ordenação equilibrada</b> = potencial diário × liquidez.
          </p>
          <p>
            <b className="text-text">Vendas</b> são inferidas pela fonte: “confirmadas” são parte do volume; o resto é estimado (piso conservador). Em itens não-commodity, todas as vendas são estimadas.
          </p>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Limitações do modo local</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1 text-sm text-text-2">
          <p>Sem login: qualquer pessoa com acesso a este computador acessa o app em localhost. As portas são publicadas apenas em 127.0.0.1; o PostgreSQL não é exposto.</p>
          <p>Requisições de outros sites são bloqueadas (verificação de Origin/Host); restaurações exigem confirmação explícita.</p>
          <p>Sem internet, a interface abre com os últimos dados armazenados, mas o mercado não é atualizado.</p>
        </CardContent>
      </Card>
    </div>
  )
}

export default function SettingsPage() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') ?? 'market'
  return (
    <div>
      <PageHeader icon={<SettingsIcon />} title="Settings" description="Mercado, precificação, sincronização, aparência, backup, importação e informações" />
      <Tabs value={tab} onValueChange={(t) => setParams({ tab: t }, { replace: true })}>
        <TabsList>
          <TabsTrigger value="market">
            <Store /> Mercado
          </TabsTrigger>
          <TabsTrigger value="pricing">
            <Wallet /> Precificação
          </TabsTrigger>
          <TabsTrigger value="sync">
            <RefreshCw /> Sincronização
          </TabsTrigger>
          <TabsTrigger value="appearance">
            <Palette /> Aparência e perfil
          </TabsTrigger>
          <TabsTrigger value="backup">
            <Database /> Backup
          </TabsTrigger>
          <TabsTrigger value="import">
            <FileSpreadsheet /> Importação
          </TabsTrigger>
          <TabsTrigger value="integrations">
            <Globe /> Integrações
          </TabsTrigger>
          <TabsTrigger value="about">
            <Info /> Sobre
          </TabsTrigger>
        </TabsList>
        <TabsContent value="market">
          <MarketTab />
        </TabsContent>
        <TabsContent value="pricing">
          <PricingTab />
        </TabsContent>
        <TabsContent value="sync">
          <SyncTab />
        </TabsContent>
        <TabsContent value="appearance">
          <AppearanceTab />
        </TabsContent>
        <TabsContent value="backup">
          <BackupTab />
        </TabsContent>
        <TabsContent value="import">
          <ImportTab />
        </TabsContent>
        <TabsContent value="integrations">
          <IntegrationsTab />
        </TabsContent>
        <TabsContent value="about">
          <AboutTab />
        </TabsContent>
      </Tabs>
    </div>
  )
}
