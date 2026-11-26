/** Types mirroring the backend responses (money always in integer copper). */

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  pages: number
}

export interface SyncState {
  ws: 'disabled' | 'connecting' | 'connected' | 'disconnected' | string
  ws_error: string | null
  ws_reconnects: number
  ws_last_message_at: string | null
  next_expected_t: number | null
  checking: string[]
  syncing: boolean
  last_sync_at: string | null
  last_result: Record<string, unknown> | null
  last_error: string | null
}

export interface Status {
  market: {
    key: string
    region: string
    grp: number
    group_name: string
    group_confirmed: boolean
    faction: string
    faction_name: string
    ah_fee_pct: number
    name: string | null
    remote_snapshot_t: number | null
  }
  snapshot: { id: number | null; t: number | null; item_count: number; fetched_at: string | null; age_minutes: number | null; stale: boolean }
  counts: { items: number; recipes: number; snapshots: number }
  sync: SyncState
  last_success_at: string | null
  last_error: { kind: string; message: string; at: string } | null
  server_time: number
}

export interface ItemStats {
  ask: number | null
  ask2: number | null
  median: number | null
  listed: number | null
  listings: number | null
  depth5: number | null
  open24: number | null
  open7d: number | null
  hi24: number | null
  lo24: number | null
  vol24: number | null
  sure24: number | null
  estimated24: number | null
  value24: number | null
  added24: number | null
  cancelled24: number | null
  expired24: number | null
  avg_listed24: number | null
  flow_hours: number | null
  last_sold_t: number | null
  last_sold_p: number | null
  is_commodity: boolean
  sales_confidence: 'confirmed_partial' | 'estimated_only'
  change24_pct: number | null
  change7d_pct: number | null
  spark_ask: (number | null)[] | null
  spark_vol: (number | null)[] | null
  liquidity: number
  liquidity_label: string
}

export interface ItemBase {
  id: number
  name: string
  quality: string | null
  icon_url: string | null
  item_class: string | null
  item_subclass: string | null
  level?: number | null
  vendor_sell?: number | null
  vendor_price?: number | null
  is_custom: boolean
}

export interface MarketRow extends ItemBase {
  stats: ItemStats
  favorite: boolean
}

export interface ProfitData {
  cost_craft: number | null
  cost_unit: number | null
  cost_complete: boolean
  missing_prices: number
  sell_price_unit: number | null
  net_revenue_unit: number | null
  sell_channel: string | null
  profit_unit: number | null
  margin_pct: number | null
  roi_pct: number | null
  vol24: number | null
  sure24: number | null
  listed: number | null
  depth5: number | null
  last_sold_t: number | null
  is_commodity: boolean | null
  liquidity: number | null
  max_daily_units: number | null
  opportunity: number | null
}

export interface ProductRef {
  id: number
  name: string
  icon_url: string | null
  quality: string | null
}

export interface RecipeRow {
  id: number
  external_id: number | null
  name: string
  profession: { id: number; name: string }
  category: string | null
  product: ProductRef | null
  yield_qty: number
  source: 'api' | 'manual'
  is_active: boolean
  cooldown_id: number | null
  cooldown_minutes: number | null
  ingredient_count: number
  favorite: boolean
  profit: ProfitData | null
}

export interface RecipeDetail extends RecipeRow {
  notes: string | null
  ingredients: {
    item_id: number
    name: string
    icon_url: string | null
    quality: string | null
    quantity: number
    unit_price: number | null
    price_source: string
    ah_price: number | null
    vendor_price: number | null
    line_cost: number | null
    listed: number | null
  }[]
  cooldown: { id: number; name: string; duration_minutes: number } | null
  pricing: { buy_strategy: string; sell_strategy: string; fee_pct: number }
}

export interface Opportunity {
  recipe_id: number
  name: string
  profession: string
  category: string | null
  product: ProductRef | null
  cost_unit: number | null
  sell_price_unit: number | null
  net_revenue_unit: number | null
  sell_channel: string | null
  profit_unit: number | null
  margin_pct: number | null
  roi_pct: number | null
  vol24: number | null
  sure24: number | null
  listed: number | null
  depth5: number | null
  last_sold_t: number | null
  is_commodity: boolean | null
  liquidity: number | null
  liquidity_label: string
  daily_potential_units: number | null
  daily_potential_profit: number | null
  max_daily_units: number | null
}

export interface Profession {
  id: number
  name: string
  slug: string
  recipes: number
  profitable: number
  losing: number
  above_min_margin: number
  avg_margin_pct: number | null
  categories: number
  top: { recipe_id: number; name: string; profit_unit: number | null; margin_pct: number | null; icon_url: string | null }[]
}

export interface Cooldown {
  id: number
  name: string
  duration_minutes: number
  profession: string | null
  character: string | null
  notes: string | null
  last_used_at: string | null
  last_duration_minutes: number | null
  next_available_at: string | null
  ready: boolean
  remaining_seconds: number
  imported: boolean
  recipes?: { id: number; name: string; cooldown_minutes: number | null }[]
}

export interface PriceBlock {
  ah_ask: number | null
  ah_median: number | null
  listed: number | null
  vol24: number | null
  sure24: number | null
  is_commodity: boolean | null
  vendor_price: number | null
  vendor_sell: number | null
  manual_price: number | null
  effective_buy: number | null
  effective_buy_source: string
  effective_sell_net: number | null
  effective_sell_channel: string
}

export interface MarketInfo {
  key: string
  region: string
  grp: number
  group_name: string
  group_confirmed: boolean
  faction: string
  faction_name: string
  house: number
  name: string | null
  snapshot_t: number | null
  listings: number | null
  units: number | null
  items: number | null
  value: number | null
  traded: number | null
  sold: number | null
  hours: number | null
  has_data: boolean
}

export type Settings = Record<string, unknown>
