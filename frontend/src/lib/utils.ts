import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export const PRICE_SOURCE_LABEL: Record<string, string> = {
  ah_ask: 'AH (menor preço)',
  ah_median: 'AH (mediana)',
  vendor: 'NPC',
  manual: 'Manual',
  target: 'Preço-alvo',
  none: 'Sem preço',
}

export const CHANNEL_LABEL: Record<string, string> = { ah: 'Auction House', vendor: 'Vendedor NPC', none: '—' }
