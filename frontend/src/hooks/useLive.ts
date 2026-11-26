import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { formatTime } from '@/lib/format'

export type LiveState = 'connecting' | 'open' | 'closed'

/** Subscribes to /api/events (server-sent events) and refreshes cached queries when the backend ingests data. */
export function useLiveEvents(): LiveState {
  const qc = useQueryClient()
  const [state, setState] = useState<LiveState>('connecting')
  useEffect(() => {
    let es: EventSource | null = null
    let retry: ReturnType<typeof setTimeout> | undefined
    let stopped = false
    const connect = () => {
      setState('connecting')
      es = new EventSource('/api/events')
      es.addEventListener('hello', () => setState('open'))
      es.onopen = () => setState('open')
      es.onerror = () => {
        setState('closed')
        es?.close()
        if (!stopped) retry = setTimeout(connect, 5000)
      }
      es.addEventListener('sync_status', () => {
        qc.invalidateQueries({ queryKey: ['status'] })
      })
      es.addEventListener('snapshot_ingested', (e) => {
        const data = JSON.parse((e as MessageEvent).data || '{}')
        qc.invalidateQueries()
        toast.success('Mercado atualizado', { description: `Snapshot de ${formatTime(data.snapshot_t)} · ${data.items ?? 0} itens` })
      })
      es.addEventListener('profit_recomputed', () => qc.invalidateQueries())
      es.addEventListener('recipes_updated', () => qc.invalidateQueries())
      es.addEventListener('spreadsheet_imported', () => {
        qc.invalidateQueries()
        toast.success('Planilha importada automaticamente')
      })
      es.addEventListener('price_alert', (e) => {
        const a = JSON.parse((e as MessageEvent).data || '{}')
        qc.invalidateQueries({ queryKey: ['alerts'] })
        toast.warning(`Alerta de preço: ${a.item}`, { description: a.condition === 'below' ? 'Preço abaixo do limite configurado' : 'Preço acima do limite configurado', duration: 10000 })
      })
    }
    connect()
    return () => {
      stopped = true
      if (retry) clearTimeout(retry)
      es?.close()
    }
  }, [qc])
  return state
}
