import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Anvil,
  Calculator,
  Gem,
  History,
  LayoutDashboard,
  Map,
  Menu,
  RefreshCw,
  ScrollText,
  Settings as SettingsIcon,
  Store,
  WifiOff,
  X,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { toast } from 'sonner'
import { Tip } from '@/components/ui/overlays'
import { Button } from '@/components/ui/button'
import { useSettings, useStatus } from '@/hooks/queries'
import { useLiveEvents, type LiveState } from '@/hooks/useLive'
import { api, errorMessage } from '@/lib/api'
import { displayPrefs, formatDateTime, relativeTime } from '@/lib/format'
import type { Status } from '@/lib/types'
import { cn } from '@/lib/utils'

const NAV = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/auction-house', label: 'Auction House', icon: Store },
  { to: '/professions', label: 'Professions', icon: ScrollText },
  { to: '/crafting', label: 'Crafting Calculator', icon: Calculator },
  { to: '/materials', label: 'Materials', icon: Gem },
  { to: '/farm', label: 'Farm Planner', icon: Map },
  { to: '/history', label: 'History', icon: History },
  { to: '/settings', label: 'Settings', icon: SettingsIcon },
]

export function applyTheme(theme: string | undefined) {
  const t = theme === 'system' || !theme ? (window.matchMedia?.('(prefers-color-scheme: light)').matches ? 'light' : 'dark') : theme
  document.documentElement.dataset.theme = t
  try {
    localStorage.setItem('forge-theme', theme ?? 'dark')
  } catch {
    /* storage unavailable */
  }
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2.5 px-5 py-5">
        <span className="flex h-8 w-8 items-center justify-center rounded-md border border-gold/40 bg-gold-soft text-gold">
          <Anvil className="h-[18px] w-[18px]" />
        </span>
        <div className="leading-tight">
          <div className="text-[13px] font-bold tracking-[0.18em] text-text">FORGE MARKET</div>
          <div className="text-[10px] tracking-wide text-muted">WoW Forever Intelligence</div>
        </div>
      </div>
      <nav className="flex-1 space-y-0.5 px-3" aria-label="Navegação principal">
        {NAV.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                'group flex items-center gap-3 rounded-md px-3 py-2 text-[13px] font-medium transition-colors',
                isActive ? 'bg-surface-3 text-text' : 'text-text-2 hover:bg-surface-2 hover:text-text',
              )
            }
          >
            {({ isActive }) => (
              <>
                <Icon className={cn('h-4 w-4', isActive ? 'text-gold' : 'text-muted group-hover:text-text-2')} />
                {label}
                {isActive && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-gold" />}
              </>
            )}
          </NavLink>
        ))}
      </nav>
      <div className="border-t border-border px-5 py-4 text-[11px] leading-relaxed text-muted">
        Dados:{' '}
        <a href="https://auctionhouse.tk.gg" target="_blank" rel="noreferrer" className="text-text-2 hover:text-gold">
          auctionhouse.tk.gg
        </a>
        <br />
        Não afiliado à Blizzard Entertainment.
      </div>
    </div>
  )
}

function ConnectionPill({ status, live }: { status?: Status; live: LiveState }) {
  const ws = status?.sync.ws
  const syncing = status?.sync.syncing
  let label = 'Conectando…'
  let color = 'var(--warn)'
  let detail = 'Aguardando o servidor local.'
  if (live === 'closed') {
    label = 'Servidor offline'
    color = 'var(--loss)'
    detail = 'Sem conexão com o backend local. Exibindo os últimos dados em cache.'
  } else if (syncing) {
    label = 'Sincronizando'
    color = 'var(--info)'
    detail = 'Baixando e processando dados do mercado.'
  } else if (ws === 'connected') {
    label = 'Ao vivo'
    color = 'var(--profit)'
    detail = 'Conectado ao WebSocket da fonte: novos snapshots chegam automaticamente.'
  } else if (ws === 'disabled') {
    label = 'Manual'
    color = 'var(--muted)'
    detail = 'Atualização ao vivo desativada.'
  } else if (ws) {
    label = 'Reconectando'
    color = 'var(--warn)'
    detail = `WebSocket ${ws}. ${status?.sync.ws_error ?? ''} Fallback por consulta periódica ativo.`
  }
  return (
    <Tip content={detail}>
      <span className="inline-flex items-center gap-2 rounded-full border border-border bg-surface-2 px-2.5 py-1 text-xs text-text-2 whitespace-nowrap">
        {live === 'closed' ? <WifiOff className="h-3.5 w-3.5 text-loss" /> : <span className={cn('h-2 w-2 rounded-full', (ws === 'connected' || syncing) && 'pulse-dot')} style={{ background: color }} />}
        {label}
      </span>
    </Tip>
  )
}

function Topbar({ onMenu, live }: { onMenu: () => void; live: LiveState }) {
  const { data: status } = useStatus()
  const { data: settings } = useSettings()
  const qc = useQueryClient()
  const sync = useMutation({
    mutationFn: () => api.post<{ status: string; message?: string; snapshot_t?: number }>('/market/sync'),
    onSuccess: (r) => {
      qc.invalidateQueries()
      if (r.status === 'success') toast.success('Novo snapshot carregado')
      else if (r.status === 'up_to_date') toast.info('Mercado já está atualizado', { description: 'A fonte publica um snapshot por hora; nada novo para baixar.' })
      else if (r.status === 'error') toast.error('Falha na atualização', { description: `${r.message ?? ''} — os últimos dados válidos foram preservados.` })
      else toast.info(r.message ?? 'Nada a atualizar')
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const m = status?.market
  const snap = status?.snapshot
  const profile = (settings?.settings['profile.name'] as string) ?? 'Jogador'
  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-border bg-bg/85 px-4 backdrop-blur md:px-6">
      <Button variant="ghost" size="icon" className="md:hidden" onClick={onMenu} aria-label="Abrir menu">
        <Menu />
      </Button>
      <div className="flex min-w-0 items-center gap-2">
        <span className="hidden text-[11px] uppercase tracking-wider text-muted sm:inline">Mercado</span>
        <span className="truncate rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium">
          {m ? (
            <>
              {m.region.toUpperCase()} · {m.group_name}
              {!m.group_confirmed && <span className="text-warn">*</span>} · {m.faction_name}
              <span className="ml-1.5 text-muted num">{m.key}</span>
            </>
          ) : (
            '…'
          )}
        </span>
      </div>
      <ConnectionPill status={status} live={live} />
      <Tip content={snap?.t ? `Snapshot de ${formatDateTime(snap.t)} (horário da Blizzard)` : 'Nenhum snapshot armazenado ainda'}>
        <span className={cn('hidden items-center gap-1.5 text-xs lg:inline-flex', snap?.stale ? 'text-warn' : 'text-text-2')}>
          <span className="text-muted">Snapshot</span>
          <span className="num">{snap?.t ? relativeTime(snap.t) : '—'}</span>
          {snap?.stale && snap.t && <span className="rounded bg-warn/10 px-1.5 text-[10px] uppercase">desatualizado</span>}
        </span>
      </Tip>
      <div className="ml-auto flex items-center gap-2">
        <Button variant="secondary" size="sm" onClick={() => sync.mutate()} disabled={sync.isPending || status?.sync.syncing} aria-label="Atualizar mercado">
          <RefreshCw className={cn(sync.isPending || status?.sync.syncing ? 'animate-spin' : '')} />
          <span className="hidden sm:inline">Atualizar</span>
        </Button>
        <NavLink to="/settings" className="flex items-center gap-2 rounded-md px-1.5 py-1 hover:bg-surface-2" title="Perfil local">
          <span className="flex h-7 w-7 items-center justify-center rounded-full border border-gold/40 bg-gold-soft text-xs font-bold text-gold">{profile.slice(0, 1).toUpperCase()}</span>
          <span className="hidden text-xs text-text-2 xl:inline">{profile}</span>
        </NavLink>
      </div>
    </header>
  )
}

export function AppLayout() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const live = useLiveEvents()
  const { data: settings } = useSettings()
  const location = useLocation()
  const theme = settings?.settings['display.theme'] as string | undefined
  const moneyFormat = settings?.settings['display.money_format'] as 'gsc' | 'gold' | undefined
  const compact = Boolean(settings?.settings['display.compact_tables'])
  const [, force] = useState(0)
  useEffect(() => {
    if (theme) applyTheme(theme)
  }, [theme])
  useEffect(() => {
    displayPrefs.moneyFormat = moneyFormat ?? 'gsc'
    document.documentElement.dataset.compact = String(compact)
    force((n) => n + 1)
  }, [moneyFormat, compact])
  useEffect(() => setMobileOpen(false), [location.pathname])
  return (
    <div className="flex min-h-full">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 border-r border-border bg-surface md:block">
        <Sidebar />
      </aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 md:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 border-r border-border bg-surface">
            <Button variant="ghost" size="icon-sm" className="absolute right-3 top-5" onClick={() => setMobileOpen(false)} aria-label="Fechar menu">
              <X />
            </Button>
            <Sidebar onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar onMenu={() => setMobileOpen(true)} live={live} />
        <main className="mx-auto w-full max-w-[1500px] flex-1 px-4 py-6 md:px-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

