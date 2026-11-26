import { useQuery } from '@tanstack/react-query'
import { CalendarDays, CheckCircle2, Clock, Flag, ListTodo, Map, Pencil, Plus, RotateCcw, Route as RouteIcon, Timer, Trash2, Zap } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { EmptyState, ItemName, ItemSearch, Money, PageHeader, Pagination, TableSkeleton } from '@/components/common'
import { Button } from '@/components/ui/button'
import { ConfirmDialog, Dialog, DialogContent, DialogFooter, Tabs, TabsContent, TabsList, TabsTrigger, Tip } from '@/components/ui/overlays'
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, Progress, Select, Table, TBody, TD, Textarea, TH, THead, TR } from '@/components/ui/primitives'
import { useAction } from '@/hooks/queries'
import { api } from '@/lib/api'
import { formatDateTime, formatDuration, formatNumber, minutesToLabel, relativeTime } from '@/lib/format'
import type { Cooldown, Page, RecipeRow } from '@/lib/types'
import { cn } from '@/lib/utils'

interface Task {
  id: number
  name: string
  location: string | null
  minutes: number | null
  instructions: string | null
  kind: 'daily' | 'optional' | 'once'
  route_id: number | null
  cooldown_id: number | null
  sort_order: number
  is_active: boolean
  imported: boolean
  status: 'pending' | 'done' | 'optional' | 'skipped'
}
interface RouteT {
  id: number
  name: string
  zone: string | null
  waypoints: string[]
  duration_minutes: number | null
  profession: string | null
  description: string | null
  notes: string | null
  is_active: boolean
  imported: boolean
  materials: { item_id: number; name: string; icon_url: string | null }[]
  stats: { sessions: number; minutes: number; value_now: number; value_unknown_units: number; value_per_hour: number | null; units_per_hour: Record<string, number> } | null
}
interface Goal {
  id: number
  name: string
  recipe_id: number | null
  recipe_name: string | null
  item_id: number | null
  item_name: string | null
  icon_url: string | null
  target_qty: number
  period: 'daily' | 'weekly' | 'once'
  notes: string | null
  is_active: boolean
  imported: boolean
  progress: number
  pct: number | null
}

const STATUS = {
  pending: { label: 'Pendente', variant: 'default' as const },
  done: { label: 'Feito', variant: 'profit' as const },
  optional: { label: 'Opcional', variant: 'outline' as const },
  skipped: { label: 'Pulado', variant: 'warn' as const },
}
const todayIso = () => new Date().toLocaleDateString('en-CA')

// =================================================================== Checklist
function TaskDialog({ open, onOpenChange, task, routes, cooldowns }: { open: boolean; onOpenChange: (o: boolean) => void; task?: Task; routes: RouteT[]; cooldowns: Cooldown[] }) {
  const empty = { name: '', location: '', minutes: '', instructions: '', kind: 'daily', route_id: '', cooldown_id: '', sort_order: '0' }
  const [f, setF] = useState(empty)
  useEffect(() => {
    if (open)
      setF(
        task
          ? { name: task.name, location: task.location ?? '', minutes: task.minutes?.toString() ?? '', instructions: task.instructions ?? '', kind: task.kind, route_id: task.route_id?.toString() ?? '', cooldown_id: task.cooldown_id?.toString() ?? '', sort_order: String(task.sort_order) }
          : empty,
      )
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, task])
  const body = () => ({
    name: f.name,
    location: f.location || null,
    minutes: f.minutes === '' ? null : Number(f.minutes),
    instructions: f.instructions || null,
    kind: f.kind,
    route_id: f.route_id ? Number(f.route_id) : null,
    cooldown_id: f.cooldown_id ? Number(f.cooldown_id) : null,
    sort_order: Number(f.sort_order) || 0,
    is_active: true,
  })
  const save = useAction(() => (task ? api.put(`/farm/tasks/${task.id}`, body()) : api.post('/farm/tasks', body())), task ? 'Tarefa atualizada' : 'Tarefa criada')
  const set = (k: keyof typeof empty) => (e: { target: { value: string } }) => setF((s) => ({ ...s, [k]: e.target.value }))
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={task ? 'Editar tarefa' : 'Nova tarefa'}>
        <div className="grid gap-3">
          <Field label="Atividade">
            <Input value={f.name} onChange={set('name')} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Local / rota">
              <Input value={f.location} onChange={set('location')} />
            </Field>
            <Field label="Minutos">
              <Input value={f.minutes} inputMode="numeric" onChange={(e) => setF((s) => ({ ...s, minutes: e.target.value.replace(/\D/g, '') }))} />
            </Field>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Field label="Tipo">
              <Select value={f.kind} onChange={set('kind')}>
                <option value="daily">Diária</option>
                <option value="optional">Opcional</option>
                <option value="once">Única</option>
              </Select>
            </Field>
            <Field label="Rota">
              <Select value={f.route_id} onChange={set('route_id')}>
                <option value="">—</option>
                {routes.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Cooldown">
              <Select value={f.cooldown_id} onChange={set('cooldown_id')}>
                <option value="">—</option>
                {cooldowns.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label="Instrução">
            <Textarea value={f.instructions} onChange={set('instructions')} />
          </Field>
          <Field label="Ordem">
            <Input value={f.sort_order} inputMode="numeric" onChange={set('sort_order')} className="w-24" />
          </Field>
        </div>
        <DialogFooter>
          <Button disabled={!f.name.trim() || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: () => onOpenChange(false) })}>
            Salvar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Checklist({ routes, cooldowns }: { routes: RouteT[]; cooldowns: Cooldown[] }) {
  const [day, setDay] = useState(todayIso())
  const q = useQuery({ queryKey: ['checklist', day], queryFn: () => api.get<{ day: string; tasks: Task[]; progress: { done: number; total: number; pct: number | null; planned_minutes: number } }>('/farm/checklist', { day }) })
  const hist = useQuery({ queryKey: ['checklist-history'], queryFn: () => api.get<{ days: { day: string; done: number; skipped: number; pending: number; optional: number }[] }>('/farm/checklist/history', { days: 14 }) })
  const setStatus = useAction(({ id, status }: { id: number; status: string }) => api.put(`/farm/checklist/${id}`, { status, day }))
  const remove = useAction((id: number) => api.del(`/farm/tasks/${id}`), 'Tarefa excluída')
  const [dialog, setDialog] = useState<{ open: boolean; task?: Task }>({ open: false })
  const [del, setDel] = useState<Task | null>(null)
  const p = q.data?.progress
  const cdById = Object.fromEntries(cooldowns.map((c) => [c.id, c]))
  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_300px]">
      <Card>
        <CardHeader>
          <div>
            <CardTitle>Rotina do dia</CardTitle>
            <CardDescription>O status reinicia automaticamente a cada dia; dias anteriores ficam no histórico.</CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <Input type="date" value={day} onChange={(e) => setDay(e.target.value || todayIso())} className="h-8 w-40 text-xs" aria-label="Dia" />
            <Button size="sm" onClick={() => setDialog({ open: true })}>
              <Plus /> Tarefa
            </Button>
          </div>
        </CardHeader>
        {p && (
          <div className="flex flex-wrap items-center gap-4 px-5 pb-3 text-sm">
            <div className="flex min-w-48 flex-1 items-center gap-3">
              <Progress value={p.pct ?? 0} className="h-2" indicatorClassName="bg-profit" />
              <span className="num whitespace-nowrap font-medium">
                {p.done}/{p.total}
              </span>
            </div>
            <span className="text-xs text-muted">
              Tempo planejado: <b className="text-text-2">{minutesToLabel(p.planned_minutes)}</b>
            </span>
          </div>
        )}
        {q.isLoading ? (
          <TableSkeleton rows={8} cols={4} />
        ) : !q.data?.tasks.length ? (
          <EmptyState icon={<ListTodo />} title="Nenhuma tarefa" description="Crie tarefas ou importe a planilha em Settings › Importação." />
        ) : (
          <div className="divide-y divide-border">
            {q.data.tasks.map((t) => {
              const cd = t.cooldown_id ? cdById[t.cooldown_id] : undefined
              return (
                <div key={t.id} className={cn('flex flex-wrap items-start gap-3 px-5 py-3', t.status === 'done' && 'opacity-60')}>
                  <button
                    onClick={() => setStatus.mutate({ id: t.id, status: t.status === 'done' ? (t.kind === 'optional' ? 'optional' : 'pending') : 'done' })}
                    className={cn('mt-0.5 flex h-5 w-5 shrink-0 cursor-pointer items-center justify-center rounded-full border', t.status === 'done' ? 'border-profit bg-profit text-[#08140b]' : 'border-border-strong hover:border-gold')}
                    aria-label={t.status === 'done' ? 'Desmarcar' : 'Marcar como feito'}
                  >
                    {t.status === 'done' && <CheckCircle2 className="h-4 w-4" />}
                  </button>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={cn('font-medium', t.status === 'done' && 'line-through')}>{t.name}</span>
                      {t.location && <span className="text-xs text-muted">· {t.location}</span>}
                      {t.minutes ? (
                        <span className="inline-flex items-center gap-1 text-xs text-muted">
                          <Timer className="h-3 w-3" />
                          {minutesToLabel(t.minutes)}
                        </span>
                      ) : null}
                      {cd && (cd.ready ? <Badge variant="profit">{cd.name}: disponível</Badge> : <Badge variant="outline">{cd.name}: {formatDuration(cd.remaining_seconds)}</Badge>)}
                    </div>
                    {t.instructions && <p className="mt-0.5 text-xs text-text-2">{t.instructions}</p>}
                  </div>
                  <div className="flex items-center gap-1">
                    <Select value={t.status} onChange={(e) => setStatus.mutate({ id: t.id, status: e.target.value })} className="h-7 text-xs" aria-label="Status">
                      {Object.entries(STATUS).map(([k, v]) => (
                        <option key={k} value={k}>
                          {v.label}
                        </option>
                      ))}
                    </Select>
                    <Button variant="ghost" size="icon-sm" onClick={() => setDialog({ open: true, task: t })} aria-label="Editar">
                      <Pencil />
                    </Button>
                    <Button variant="ghost" size="icon-sm" onClick={() => setDel(t)} aria-label="Excluir">
                      <Trash2 />
                    </Button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <CalendarDays className="h-4 w-4 text-muted" /> Últimos dias
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-1.5">
          {!hist.data?.days.length && <p className="text-sm text-muted">Sem histórico ainda.</p>}
          {hist.data?.days
            .slice()
            .reverse()
            .map((d) => (
              <button key={d.day} onClick={() => setDay(d.day)} className="flex w-full cursor-pointer items-center justify-between rounded px-2 py-1 text-sm hover:bg-surface-2">
                <span className="text-text-2">{new Date(d.day + 'T12:00:00').toLocaleDateString('pt-BR', { weekday: 'short', day: '2-digit', month: '2-digit' })}</span>
                <span className="text-xs">
                  <span className="text-profit">{d.done} feitas</span>
                  {d.skipped ? <span className="text-warn"> · {d.skipped} puladas</span> : null}
                </span>
              </button>
            ))}
        </CardContent>
      </Card>
      <TaskDialog open={dialog.open} task={dialog.task} onOpenChange={(o) => setDialog({ open: o })} routes={routes} cooldowns={cooldowns} />
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title="Excluir tarefa?" description={`"${del?.name}" e seu histórico serão excluídos.`} destructive confirmLabel="Excluir" onConfirm={() => del && remove.mutate(del.id, { onSuccess: () => setDel(null) })} />
    </div>
  )
}

// =================================================================== Routes
function RouteDialog({ open, onOpenChange, route }: { open: boolean; onOpenChange: (o: boolean) => void; route?: RouteT }) {
  const [name, setName] = useState('')
  const [zone, setZone] = useState('')
  const [waypoints, setWaypoints] = useState('')
  const [duration, setDuration] = useState('')
  const [profession, setProfession] = useState('')
  const [description, setDescription] = useState('')
  const [notes, setNotes] = useState('')
  const [materials, setMaterials] = useState<{ id: number; name: string }[]>([])
  useEffect(() => {
    if (!open) return
    setName(route?.name ?? '')
    setZone(route?.zone ?? '')
    setWaypoints(route?.waypoints.join(' → ') ?? '')
    setDuration(route?.duration_minutes?.toString() ?? '')
    setProfession(route?.profession ?? '')
    setDescription(route?.description ?? '')
    setNotes(route?.notes ?? '')
    setMaterials(route?.materials.map((m) => ({ id: m.item_id, name: m.name })) ?? [])
  }, [open, route])
  const body = () => ({
    name,
    zone: zone || null,
    waypoints: waypoints.split(/→|->|\n/).map((w) => w.trim()).filter(Boolean),
    duration_minutes: duration ? Number(duration) : null,
    profession: profession || null,
    description: description || null,
    notes: notes || null,
    is_active: true,
    material_ids: materials.map((m) => m.id),
  })
  const save = useAction(() => (route ? api.put(`/farm/routes/${route.id}`, body()) : api.post('/farm/routes', body())), route ? 'Rota atualizada' : 'Rota criada')
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={route ? 'Editar rota' : 'Nova rota'} wide>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Nome">
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label="Zona">
            <Input value={zone} onChange={(e) => setZone(e.target.value)} />
          </Field>
          <Field label="Locais (separe com →)" className="sm:col-span-2">
            <Input value={waypoints} onChange={(e) => setWaypoints(e.target.value)} placeholder="Ponto A → Ponto B → Ponto C" />
          </Field>
          <Field label="Duração (min)">
            <Input value={duration} inputMode="numeric" onChange={(e) => setDuration(e.target.value.replace(/\D/g, ''))} />
          </Field>
          <Field label="Profissão">
            <Input value={profession} onChange={(e) => setProfession(e.target.value)} />
          </Field>
          <Field label="Descrição" className="sm:col-span-2">
            <Textarea value={description} onChange={(e) => setDescription(e.target.value)} />
          </Field>
          <Field label="Materiais obtidos nesta rota" className="sm:col-span-2">
            <div className="flex flex-wrap gap-1.5">
              {materials.map((m) => (
                <Badge key={m.id} className="gap-1.5">
                  {m.name}
                  <button className="cursor-pointer text-muted hover:text-loss" onClick={() => setMaterials((s) => s.filter((x) => x.id !== m.id))} aria-label={`Remover ${m.name}`}>
                    ×
                  </button>
                </Badge>
              ))}
            </div>
            <ItemSearch placeholder="Adicionar material…" onSelect={(it) => setMaterials((s) => (s.some((x) => x.id === it.id) ? s : [...s, { id: it.id, name: it.name }]))} />
          </Field>
          <Field label="Observações" className="sm:col-span-2">
            <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Field>
        </div>
        <DialogFooter>
          <Button disabled={!name.trim() || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: () => onOpenChange(false) })}>
            Salvar rota
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Routes({ routes, loading, onRecord }: { routes: RouteT[]; loading: boolean; onRecord: (routeId: number) => void }) {
  const [dialog, setDialog] = useState<{ open: boolean; route?: RouteT }>({ open: false })
  const [del, setDel] = useState<RouteT | null>(null)
  const remove = useAction((id: number) => api.del(`/farm/routes/${id}`), 'Rota excluída')
  return (
    <>
      <div className="mb-3 flex justify-end">
        <Button onClick={() => setDialog({ open: true })}>
          <Plus /> Nova rota
        </Button>
      </div>
      {loading ? (
        <TableSkeleton />
      ) : !routes.length ? (
        <Card>
          <EmptyState icon={<RouteIcon />} title="Nenhuma rota" description="Cadastre suas rotas de farm ou importe a planilha." />
        </Card>
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          {routes.map((r) => (
            <Card key={r.id} className="p-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h3 className="flex items-center gap-2 font-semibold">
                    {r.name}
                    {r.imported && <Badge variant="outline">planilha</Badge>}
                  </h3>
                  <p className="text-xs text-muted">
                    {[r.profession, r.duration_minutes ? minutesToLabel(r.duration_minutes) : null].filter(Boolean).join(' · ') || 'sem duração definida'}
                  </p>
                </div>
                <div className="flex gap-1">
                  <Button variant="secondary" size="xs" onClick={() => onRecord(r.id)}>
                    <Zap /> Registrar
                  </Button>
                  <Button variant="ghost" size="icon-sm" onClick={() => setDialog({ open: true, route: r })} aria-label="Editar rota">
                    <Pencil />
                  </Button>
                  <Button variant="ghost" size="icon-sm" onClick={() => setDel(r)} aria-label="Excluir rota">
                    <Trash2 />
                  </Button>
                </div>
              </div>
              {r.waypoints.length > 0 && (
                <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
                  {r.waypoints.map((w, i) => (
                    <span key={i} className="flex items-center gap-1.5">
                      <span className="rounded-md border border-border bg-surface-2 px-2 py-0.5">{w}</span>
                      {i < r.waypoints.length - 1 && <span className="text-gold">→</span>}
                    </span>
                  ))}
                </div>
              )}
              {r.description && <p className="mt-2 text-sm text-text-2">{r.description}</p>}
              {r.materials.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {r.materials.map((m) => (
                    <span key={m.item_id} className="flex items-center gap-1.5 rounded-md border border-border bg-surface-2 px-2 py-1 text-xs">
                      <ItemName name={m.name} icon={m.icon_url} size={16} />
                      {r.stats?.units_per_hour[String(m.item_id)] !== undefined && <span className="num text-muted">{formatNumber(r.stats.units_per_hour[String(m.item_id)], 1)}/h</span>}
                    </span>
                  ))}
                </div>
              )}
              <div className="mt-3 flex flex-wrap gap-4 border-t border-border pt-3 text-xs text-muted">
                {r.stats ? (
                  <>
                    <span>
                      {r.stats.sessions} sessões · {minutesToLabel(r.stats.minutes)}
                    </span>
                    <Tip content="Valor dos materiais registrados a preços atuais (líquido de taxa), dividido pelo tempo registrado.">
                      <span className="cursor-help">
                        Valor/hora: <Money copper={r.stats.value_per_hour} className="text-text" />
                      </span>
                    </Tip>
                  </>
                ) : (
                  <span>Nenhuma atividade registrada nesta rota.</span>
                )}
              </div>
              {r.notes && <p className="mt-2 text-[11px] text-muted">{r.notes}</p>}
            </Card>
          ))}
        </div>
      )}
      <RouteDialog open={dialog.open} route={dialog.route} onOpenChange={(o) => setDialog({ open: o })} />
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title="Excluir rota?" description={`"${del?.name}" será excluída. As atividades registradas são mantidas.`} destructive confirmLabel="Excluir" onConfirm={() => del && remove.mutate(del.id, { onSuccess: () => setDel(null) })} />
    </>
  )
}

// =================================================================== Activities
interface Activity {
  id: number
  route_id: number | null
  route_name: string | null
  performed_at: string
  duration_minutes: number
  is_optional: boolean
  notes: string | null
  items: { item_id: number; name: string; icon_url: string | null; quantity: number; unit_value_copper: number | null }[]
  value_at_record: number
  value_partial: boolean
  value_per_hour: number | null
}

function ActivityForm({ routes, presetRoute, onDone }: { routes: RouteT[]; presetRoute: number | null; onDone: () => void }) {
  const [routeId, setRouteId] = useState(presetRoute ? String(presetRoute) : '')
  const [duration, setDuration] = useState('')
  const [when, setWhen] = useState(() => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16))
  const [optional, setOptional] = useState(false)
  const [notes, setNotes] = useState('')
  const [items, setItems] = useState<{ id: number; name: string; icon_url: string | null; qty: string }[]>([])
  useEffect(() => {
    if (presetRoute) {
      setRouteId(String(presetRoute))
      const r = routes.find((x) => x.id === presetRoute)
      if (r) {
        setDuration(r.duration_minutes?.toString() ?? '')
        setItems(r.materials.map((m) => ({ id: m.item_id, name: m.name, icon_url: m.icon_url, qty: '' })))
      }
    }
  }, [presetRoute, routes])
  const save = useAction(
    () =>
      api.post('/farm/activities', {
        route_id: routeId ? Number(routeId) : null,
        performed_at: new Date(when).toISOString(),
        duration_minutes: Number(duration) || 0,
        is_optional: optional,
        notes: notes || null,
        items: items.filter((i) => Number(i.qty) > 0).map((i) => ({ item_id: i.id, quantity: Number(i.qty) })),
      }),
    'Atividade registrada',
  )
  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>Registrar atividade</CardTitle>
          <CardDescription>Materiais são avaliados pelo valor líquido de venda no momento do registro.</CardDescription>
        </div>
      </CardHeader>
      <CardContent className="grid gap-3">
        <Field label="Rota">
          <Select
            value={routeId}
            onChange={(e) => {
              setRouteId(e.target.value)
              const r = routes.find((x) => x.id === Number(e.target.value))
              if (r && !items.length) setItems(r.materials.map((m) => ({ id: m.item_id, name: m.name, icon_url: m.icon_url, qty: '' })))
              if (r && !duration && r.duration_minutes) setDuration(String(r.duration_minutes))
            }}
          >
            <option value="">Sem rota (atividade avulsa)</option>
            {routes.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </Select>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Quando">
            <Input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
          </Field>
          <Field label="Duração (min)">
            <Input value={duration} inputMode="numeric" onChange={(e) => setDuration(e.target.value.replace(/\D/g, ''))} />
          </Field>
        </div>
        <Field label="Materiais obtidos">
          <div className="space-y-1.5">
            {items.map((i, idx) => (
              <div key={i.id} className="flex items-center gap-2">
                <ItemName name={i.name} icon={i.icon_url} size={20} className="flex-1" />
                <Input value={i.qty} placeholder="qtd" inputMode="numeric" className="h-8 w-24 num" onChange={(e) => setItems((s) => s.map((x, j) => (j === idx ? { ...x, qty: e.target.value.replace(/\D/g, '') } : x)))} aria-label={`Quantidade de ${i.name}`} />
                <Button variant="ghost" size="icon-sm" onClick={() => setItems((s) => s.filter((_, j) => j !== idx))} aria-label="Remover">
                  <Trash2 />
                </Button>
              </div>
            ))}
            <ItemSearch placeholder="Adicionar material…" onSelect={(it) => setItems((s) => (s.some((x) => x.id === it.id) ? s : [...s, { id: it.id, name: it.name, icon_url: it.icon_url, qty: '' }]))} />
          </div>
        </Field>
        <label className="flex items-center gap-2 text-sm text-text-2">
          <input type="checkbox" checked={optional} onChange={(e) => setOptional(e.target.checked)} /> Atividade opcional
        </label>
        <Field label="Observações">
          <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        <Button
          disabled={save.isPending || !duration}
          onClick={() =>
            save.mutate(undefined, {
              onSuccess: () => {
                setItems([])
                setNotes('')
                setDuration('')
                onDone()
              },
            })
          }
        >
          Registrar
        </Button>
      </CardContent>
    </Card>
  )
}

function Activities({ routes, presetRoute, clearPreset }: { routes: RouteT[]; presetRoute: number | null; clearPreset: () => void }) {
  const [page, setPage] = useState(1)
  const q = useQuery({ queryKey: ['activities', page], queryFn: () => api.get<Page<Activity>>('/farm/activities', { page, page_size: 15 }) })
  const remove = useAction((id: number) => api.del(`/farm/activities/${id}`), 'Atividade excluída')
  return (
    <div className="grid gap-4 xl:grid-cols-[380px_1fr]">
      <ActivityForm routes={routes} presetRoute={presetRoute} onDone={clearPreset} />
      <Card>
        <CardHeader>
          <CardTitle>Histórico de atividades</CardTitle>
        </CardHeader>
        {q.isLoading ? (
          <TableSkeleton rows={5} cols={4} />
        ) : !q.data?.items.length ? (
          <EmptyState title="Nenhuma atividade registrada" />
        ) : (
          <>
            <Table>
              <THead>
                <TR className="hover:bg-transparent">
                  <TH>Quando</TH>
                  <TH>Rota</TH>
                  <TH className="text-right">Duração</TH>
                  <TH>Materiais</TH>
                  <TH className="text-right">Valor (no registro)</TH>
                  <TH className="text-right">Por hora</TH>
                  <TH />
                </TR>
              </THead>
              <TBody>
                {q.data.items.map((a) => (
                  <TR key={a.id}>
                    <TD className="text-xs text-text-2">
                      {formatDateTime(a.performed_at)}
                      <div className="text-muted">{relativeTime(a.performed_at)}</div>
                    </TD>
                    <TD>
                      {a.route_name ?? <span className="text-muted">avulsa</span>}
                      {a.is_optional && <Badge variant="outline" className="ml-1">opcional</Badge>}
                    </TD>
                    <TD className="num text-right">{minutesToLabel(a.duration_minutes)}</TD>
                    <TD className="max-w-xs">
                      <div className="flex flex-wrap gap-1.5">
                        {a.items.map((i) => (
                          <span key={i.item_id} className="flex items-center gap-1 text-xs">
                            <ItemName name={`${formatNumber(i.quantity)}× ${i.name}`} icon={i.icon_url} size={16} />
                          </span>
                        ))}
                      </div>
                    </TD>
                    <TD className="text-right">
                      <Money copper={a.value_at_record} />
                      {a.value_partial && <div className="text-[10px] text-warn">parcial</div>}
                    </TD>
                    <TD className="text-right">
                      <Money copper={a.value_per_hour} />
                    </TD>
                    <TD>
                      <Button variant="ghost" size="icon-sm" onClick={() => remove.mutate(a.id)} aria-label="Excluir atividade">
                        <Trash2 />
                      </Button>
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
            <Pagination page={q.data.page} pages={q.data.pages} total={q.data.total} pageSize={15} onPage={setPage} />
          </>
        )}
      </Card>
    </div>
  )
}

// =================================================================== Goals
function GoalDialog({ open, onOpenChange, goal }: { open: boolean; onOpenChange: (o: boolean) => void; goal?: Goal }) {
  const [name, setName] = useState('')
  const [target, setTarget] = useState('')
  const [period, setPeriod] = useState('daily')
  const [notes, setNotes] = useState('')
  const [item, setItem] = useState<{ id: number; name: string } | null>(null)
  useEffect(() => {
    if (!open) return
    setName(goal?.name ?? '')
    setTarget(goal?.target_qty.toString() ?? '')
    setPeriod(goal?.period ?? 'daily')
    setNotes(goal?.notes ?? '')
    setItem(goal?.item_id ? { id: goal.item_id, name: goal.item_name ?? '' } : null)
  }, [open, goal])
  const body = () => ({ name, target_qty: Number(target.replace(',', '.')), period, notes: notes || null, item_id: item?.id ?? null, recipe_id: goal?.recipe_id ?? null, is_active: true })
  const save = useAction(() => (goal ? api.put(`/farm/goals/${goal.id}`, body()) : api.post('/farm/goals', body())), 'Meta salva')
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={goal ? 'Editar meta' : 'Nova meta'}>
        <div className="grid gap-3">
          <Field label="Nome">
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Meta">
              <Input value={target} inputMode="decimal" onChange={(e) => setTarget(e.target.value.replace(/[^0-9.,]/g, ''))} />
            </Field>
            <Field label="Período">
              <Select value={period} onChange={(e) => setPeriod(e.target.value)}>
                <option value="daily">Diária</option>
                <option value="weekly">Semanal</option>
                <option value="once">Única</option>
              </Select>
            </Field>
          </div>
          {!goal?.recipe_id && (
            <Field label="Item relacionado (opcional)">
              {item ? (
                <div className="flex items-center justify-between rounded-md border border-border bg-surface-2 px-3 py-2 text-sm">
                  {item.name}
                  <Button variant="ghost" size="xs" onClick={() => setItem(null)}>
                    Remover
                  </Button>
                </div>
              ) : (
                <ItemSearch onSelect={setItem} />
              )}
            </Field>
          )}
          <Field label="Observações">
            <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Field>
        </div>
        <DialogFooter>
          <Button disabled={!name.trim() || !target || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: () => onOpenChange(false) })}>
            Salvar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Goals() {
  const q = useQuery({ queryKey: ['goals'], queryFn: () => api.get<{ goals: Goal[] }>('/farm/goals') })
  const [dialog, setDialog] = useState<{ open: boolean; goal?: Goal }>({ open: false })
  const [del, setDel] = useState<Goal | null>(null)
  const [amounts, setAmounts] = useState<Record<number, string>>({})
  const progress = useAction(({ id, quantity }: { id: number; quantity: number }) => api.post(`/farm/goals/${id}/progress`, { quantity }), 'Progresso registrado')
  const remove = useAction((id: number) => api.del(`/farm/goals/${id}`), 'Meta excluída')
  const periodLabel = { daily: 'hoje', weekly: 'nesta semana', once: 'total' }
  return (
    <>
      <div className="mb-3 flex justify-end">
        <Button onClick={() => setDialog({ open: true })}>
          <Plus /> Nova meta
        </Button>
      </div>
      {q.isLoading ? (
        <TableSkeleton />
      ) : !q.data?.goals.length ? (
        <Card>
          <EmptyState icon={<Flag />} title="Nenhuma meta" />
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {q.data.goals.map((g) => (
            <Card key={g.id} className={cn('p-4', !g.is_active && 'opacity-60')}>
              <div className="flex items-start justify-between gap-2">
                <ItemName name={g.name} icon={g.icon_url} size={28} sub={g.recipe_name ? `Receita: ${g.recipe_name}` : g.item_name ? `Item: ${g.item_name}` : undefined} />
                <div className="flex">
                  <Button variant="ghost" size="icon-sm" onClick={() => setDialog({ open: true, goal: g })} aria-label="Editar meta">
                    <Pencil />
                  </Button>
                  <Button variant="ghost" size="icon-sm" onClick={() => setDel(g)} aria-label="Excluir meta">
                    <Trash2 />
                  </Button>
                </div>
              </div>
              <div className="mt-3 flex items-baseline justify-between text-sm">
                <span className="num">
                  <b className="text-lg">{formatNumber(g.progress, 2)}</b> <span className="text-muted">/ {formatNumber(g.target_qty, 2)}</span>
                </span>
                <span className="text-xs text-muted">{periodLabel[g.period]}</span>
              </div>
              <Progress value={g.pct ?? 0} className="mt-1.5" indicatorClassName={(g.pct ?? 0) >= 100 ? 'bg-profit' : 'bg-gold'} />
              {g.notes && <p className="mt-2 line-clamp-2 text-[11px] text-muted">{g.notes}</p>}
              <div className="mt-3 flex gap-2">
                <Input value={amounts[g.id] ?? ''} onChange={(e) => setAmounts((s) => ({ ...s, [g.id]: e.target.value.replace(/[^0-9.,-]/g, '') }))} placeholder="+ qtd" className="h-8 num" aria-label="Quantidade" />
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={!amounts[g.id]}
                  onClick={() => progress.mutate({ id: g.id, quantity: Number(amounts[g.id].replace(',', '.')) }, { onSuccess: () => setAmounts((s) => ({ ...s, [g.id]: '' })) })}
                >
                  Registrar
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}
      <GoalDialog open={dialog.open} goal={dialog.goal} onOpenChange={(o) => setDialog({ open: o })} />
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title="Excluir meta?" description={`"${del?.name}" e seu progresso serão excluídos.`} destructive confirmLabel="Excluir" onConfirm={() => del && remove.mutate(del.id, { onSuccess: () => setDel(null) })} />
    </>
  )
}

// =================================================================== Cooldowns
function CooldownDialog({ open, onOpenChange, cd }: { open: boolean; onOpenChange: (o: boolean) => void; cd?: Cooldown }) {
  const [name, setName] = useState('')
  const [hours, setHours] = useState('')
  const [minutes, setMinutes] = useState('')
  const [profession, setProfession] = useState('')
  const [character, setCharacter] = useState('')
  const [notes, setNotes] = useState('')
  const [recipes, setRecipes] = useState<{ id: number; name: string }[]>([])
  const [search, setSearch] = useState('')
  const found = useQuery({ queryKey: ['cd-recipe-search', search], queryFn: () => api.get<Page<RecipeRow>>('/recipes', { search, page_size: 8 }), enabled: search.length >= 2 })
  useEffect(() => {
    if (!open) return
    setName(cd?.name ?? '')
    setHours(cd ? String(Math.floor(cd.duration_minutes / 60)) : '')
    setMinutes(cd ? String(cd.duration_minutes % 60) : '0')
    setProfession(cd?.profession ?? '')
    setCharacter(cd?.character ?? '')
    setNotes(cd?.notes ?? '')
    setRecipes(cd?.recipes?.map((r) => ({ id: r.id, name: r.name })) ?? [])
    setSearch('')
  }, [open, cd])
  const duration = (Number(hours) || 0) * 60 + (Number(minutes) || 0)
  const body = () => ({ name, duration_minutes: duration, profession: profession || null, character: character || null, notes: notes || null, recipe_ids: recipes.map((r) => r.id) })
  const save = useAction(() => (cd ? api.put(`/cooldowns/${cd.id}`, body()) : api.post('/cooldowns', body())), 'Cooldown salvo')
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title={cd ? 'Editar cooldown' : 'Novo cooldown'} description="Cada cooldown tem sua própria duração. Várias receitas podem compartilhar o mesmo cooldown.">
        <div className="grid gap-3">
          <Field label="Nome">
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Duração (horas)">
              <Input value={hours} inputMode="numeric" onChange={(e) => setHours(e.target.value.replace(/\D/g, ''))} />
            </Field>
            <Field label="+ minutos">
              <Input value={minutes} inputMode="numeric" onChange={(e) => setMinutes(e.target.value.replace(/\D/g, ''))} />
            </Field>
            <Field label="Profissão">
              <Input value={profession} onChange={(e) => setProfession(e.target.value)} />
            </Field>
            <Field label="Personagem">
              <Input value={character} onChange={(e) => setCharacter(e.target.value)} />
            </Field>
          </div>
          <Field label="Receitas que compartilham este cooldown">
            <div className="flex flex-wrap gap-1.5">
              {recipes.map((r) => (
                <Badge key={r.id} className="gap-1.5">
                  {r.name}
                  <button className="cursor-pointer text-muted hover:text-loss" onClick={() => setRecipes((s) => s.filter((x) => x.id !== r.id))} aria-label={`Remover ${r.name}`}>
                    ×
                  </button>
                </Badge>
              ))}
            </div>
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Buscar receita para vincular…" />
            {found.data?.items.map((r) => (
              <button key={r.id} className="w-full cursor-pointer rounded px-2 py-1 text-left text-sm hover:bg-surface-3" onClick={() => { setRecipes((s) => (s.some((x) => x.id === r.id) ? s : [...s, { id: r.id, name: r.name }])); setSearch('') }}>
                {r.name} <span className="text-xs text-muted">· {r.profession.name}</span>
              </button>
            ))}
          </Field>
          <Field label="Observações">
            <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Field>
        </div>
        <DialogFooter>
          <Button disabled={!name.trim() || duration <= 0 || save.isPending} onClick={() => save.mutate(undefined, { onSuccess: () => onOpenChange(false) })}>
            Salvar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Cooldowns() {
  const q = useQuery({ queryKey: ['cooldowns'], queryFn: () => api.get<{ cooldowns: Cooldown[] }>('/cooldowns'), refetchInterval: 60_000 })
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [])
  const [dialog, setDialog] = useState<{ open: boolean; cd?: Cooldown }>({ open: false })
  const [del, setDel] = useState<Cooldown | null>(null)
  const [useAt, setUseAt] = useState<{ cd: Cooldown; when: string; recipe: string } | null>(null)
  const use = useAction(({ id, used_at, recipe_id }: { id: number; used_at?: string; recipe_id?: number | null }) => api.post(`/cooldowns/${id}/use`, { used_at, recipe_id }), 'Uso registrado')
  const reset = useAction((id: number) => api.post(`/cooldowns/${id}/reset`), 'Cooldown liberado')
  const remove = useAction((id: number) => api.del(`/cooldowns/${id}`), 'Cooldown excluído')
  return (
    <>
      <div className="mb-3 flex justify-end">
        <Button onClick={() => setDialog({ open: true })}>
          <Plus /> Novo cooldown
        </Button>
      </div>
      {q.isLoading ? (
        <TableSkeleton />
      ) : !q.data?.cooldowns.length ? (
        <Card>
          <EmptyState icon={<Clock />} title="Nenhum cooldown" />
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {q.data.cooldowns.map((c) => {
            const remaining = c.next_available_at ? Math.max(0, Math.round((new Date(c.next_available_at).getTime() - now) / 1000)) : 0
            const total = (c.last_duration_minutes ?? c.duration_minutes) * 60
            const ready = remaining === 0
            return (
              <Card key={c.id} className={cn('p-4', ready ? 'border-profit/30' : '')}>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="font-semibold">{c.name}</h3>
                    <p className="text-xs text-muted">
                      {[c.profession, c.character, `${minutesToLabel(c.duration_minutes)}`].filter(Boolean).join(' · ')}
                    </p>
                  </div>
                  <div className="flex">
                    <Button variant="ghost" size="icon-sm" onClick={() => setDialog({ open: true, cd: c })} aria-label="Editar">
                      <Pencil />
                    </Button>
                    <Button variant="ghost" size="icon-sm" onClick={() => setDel(c)} aria-label="Excluir">
                      <Trash2 />
                    </Button>
                  </div>
                </div>
                <div className="mt-4 text-center">
                  <div className={cn('num text-2xl font-semibold', ready ? 'text-profit' : 'text-text')}>{ready ? 'Disponível' : formatDuration(remaining)}</div>
                  <div className="mt-1 text-xs text-muted">{c.last_used_at ? `Último uso ${relativeTime(c.last_used_at)} · ${formatDateTime(c.last_used_at)}` : 'Nenhum uso registrado'}</div>
                  {!ready && c.next_available_at && <div className="text-xs text-muted">Libera em {formatDateTime(c.next_available_at)}</div>}
                </div>
                {!ready && <Progress value={total ? ((total - remaining) / total) * 100 : 0} className="mt-3" />}
                {!!c.recipes?.length && (
                  <div className="mt-3 flex flex-wrap gap-1">
                    {c.recipes.map((r) => (
                      <Badge key={r.id} variant="outline">
                        {r.name}
                        {r.cooldown_minutes && r.cooldown_minutes !== c.duration_minutes ? ` (${minutesToLabel(r.cooldown_minutes)})` : ''}
                      </Badge>
                    ))}
                  </div>
                )}
                {c.notes && <p className="mt-2 line-clamp-3 text-[11px] text-muted">{c.notes}</p>}
                <div className="mt-3 flex gap-2">
                  <Button size="sm" className="flex-1" onClick={() => (c.recipes?.length ? setUseAt({ cd: c, when: '', recipe: '' }) : use.mutate({ id: c.id }))}>
                    <Zap /> Usei agora
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => setUseAt({ cd: c, when: new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16), recipe: '' })}>
                    Outro horário
                  </Button>
                  {!ready && (
                    <Tip content="Marcar como disponível">
                      <Button size="sm" variant="ghost" onClick={() => reset.mutate(c.id)} aria-label="Liberar">
                        <RotateCcw />
                      </Button>
                    </Tip>
                  )}
                </div>
              </Card>
            )
          })}
        </div>
      )}
      <Dialog open={!!useAt} onOpenChange={(o) => !o && setUseAt(null)}>
        <DialogContent title={`Registrar uso: ${useAt?.cd.name ?? ''}`} description="A disponibilidade é calculada a partir do último uso real registrado.">
          {useAt && (
            <div className="grid gap-3">
              {useAt.when !== '' && (
                <Field label="Quando">
                  <Input type="datetime-local" value={useAt.when} onChange={(e) => setUseAt({ ...useAt, when: e.target.value })} />
                </Field>
              )}
              {!!useAt.cd.recipes?.length && (
                <Field label="Receita usada" hint="Receitas podem ter duração própria dentro do cooldown compartilhado.">
                  <Select value={useAt.recipe} onChange={(e) => setUseAt({ ...useAt, recipe: e.target.value })}>
                    <option value="">— (duração padrão do cooldown)</option>
                    {useAt.cd.recipes.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name} {r.cooldown_minutes ? `(${minutesToLabel(r.cooldown_minutes)})` : ''}
                      </option>
                    ))}
                  </Select>
                </Field>
              )}
            </div>
          )}
          <DialogFooter>
            <Button
              onClick={() =>
                useAt &&
                use.mutate(
                  { id: useAt.cd.id, used_at: useAt.when ? new Date(useAt.when).toISOString() : undefined, recipe_id: useAt.recipe ? Number(useAt.recipe) : null },
                  { onSuccess: () => setUseAt(null) },
                )
              }
            >
              Registrar uso
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <CooldownDialog open={dialog.open} cd={dialog.cd} onOpenChange={(o) => setDialog({ open: o })} />
      <ConfirmDialog open={!!del} onOpenChange={(o) => !o && setDel(null)} title="Excluir cooldown?" description={`"${del?.name}" será excluído e desvinculado das receitas.`} destructive confirmLabel="Excluir" onConfirm={() => del && remove.mutate(del.id, { onSuccess: () => setDel(null) })} />
    </>
  )
}

export default function Farm() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') ?? 'checklist'
  const [presetRoute, setPresetRoute] = useState<number | null>(null)
  const routes = useQuery({ queryKey: ['routes'], queryFn: () => api.get<{ routes: RouteT[] }>('/farm/routes') })
  const cds = useQuery({ queryKey: ['cooldowns'], queryFn: () => api.get<{ cooldowns: Cooldown[] }>('/cooldowns') })
  const setTab = (t: string) => setParams({ tab: t }, { replace: true })
  return (
    <div>
      <PageHeader icon={<Map />} title="Farm Planner" description="Rotina diária, rotas, atividades de farm, metas e cooldowns" />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="checklist">
            <ListTodo /> Checklist
          </TabsTrigger>
          <TabsTrigger value="routes">
            <RouteIcon /> Rotas
          </TabsTrigger>
          <TabsTrigger value="activities">
            <Zap /> Atividades
          </TabsTrigger>
          <TabsTrigger value="goals">
            <Flag /> Metas
          </TabsTrigger>
          <TabsTrigger value="cooldowns">
            <Clock /> Cooldowns
          </TabsTrigger>
        </TabsList>
        <TabsContent value="checklist">
          <Checklist routes={routes.data?.routes ?? []} cooldowns={cds.data?.cooldowns ?? []} />
        </TabsContent>
        <TabsContent value="routes">
          <Routes
            routes={routes.data?.routes ?? []}
            loading={routes.isLoading}
            onRecord={(id) => {
              setPresetRoute(id)
              setTab('activities')
            }}
          />
        </TabsContent>
        <TabsContent value="activities">
          <Activities routes={routes.data?.routes ?? []} presetRoute={presetRoute} clearPreset={() => setPresetRoute(null)} />
        </TabsContent>
        <TabsContent value="goals">
          <Goals />
        </TabsContent>
        <TabsContent value="cooldowns">
          <Cooldowns />
        </TabsContent>
      </Tabs>
    </div>
  )
}
