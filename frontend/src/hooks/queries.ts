import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, errorMessage } from '@/lib/api'
import type { Settings, Status } from '@/lib/types'

export function useStatus() {
  return useQuery({ queryKey: ['status'], queryFn: () => api.get<Status>('/status'), refetchInterval: 60_000 })
}

export function useSettings() {
  return useQuery({
    queryKey: ['settings'],
    queryFn: () => api.get<{ settings: Settings; defaults: Settings; market: Record<string, unknown> }>('/settings'),
    staleTime: 30_000,
  })
}

export function usePageSize(): number {
  const { data } = useSettings()
  return Number(data?.settings['display.page_size'] ?? 50)
}

export function useUpdateSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (changes: Settings) => api.put<{ settings: Settings; changed: string[] }>('/settings', { changes }),
    onSuccess: (res) => {
      qc.invalidateQueries()
      if (res.changed.length) toast.success('Configurações salvas')
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
}

export function useFavoriteToggle() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ itemId, recipeId, favorite }: { itemId?: number; recipeId?: number; favorite: boolean }) => {
      if (favorite) await api.del('/favorites', itemId ? { item_id: itemId } : { recipe_id: recipeId })
      else await api.post('/favorites', itemId ? { item_id: itemId } : { recipe_id: recipeId })
    },
    onSuccess: () => qc.invalidateQueries(),
    onError: (e) => toast.error(errorMessage(e)),
  })
}

/** Shorthand for mutations that refresh everything and toast. */
export function useAction<TVars, TRes = unknown>(fn: (v: TVars) => Promise<TRes>, success?: string | ((r: TRes) => string)) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => {
      qc.invalidateQueries()
      if (success) toast.success(typeof success === 'function' ? success(r) : success)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
}
