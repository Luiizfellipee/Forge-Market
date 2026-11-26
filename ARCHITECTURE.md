# Arquitetura

Monólito modular, três containers:

```
navegador ──► frontend (nginx :80 → 127.0.0.1:3000)
                 ├─ arquivos estáticos (React SPA + service worker PWA)
                 └─ /api/* ──► backend (FastAPI :8000 → 127.0.0.1:8000)
                                  ├─ PostgreSQL 17 (rede interna, sem porta publicada)
                                  ├─ HTTPS ──► auctionhouse.tk.gg  (fonte principal)
                                  ├─ WSS   ──► auctionhouse.tk.gg/api/live
                                  └─ HTTPS ──► Battle.net API (opcional)
```

## Backend (`backend/app`)

| Camada | Pasta | Responsabilidade |
|---|---|---|
| Domínio | `domain/` | Funções puras: dinheiro (`money`), regras de preço (`pricing`), economia de crafting (`crafting`), liquidez (`liquidity`). Sem I/O; 100% testado. |
| Integrações | `integrations/tkgg`, `integrations/blizzard` | Cliente HTTP com retry, parser por nome de campo, listener WebSocket, OAuth Blizzard. |
| Persistência | `models/`, `alembic/` | SQLAlchemy 2 + migrações Alembic. |
| Serviços | `services/` | Sincronização, ingestão de snapshots, importação de receitas, rentabilidade, histórico, alertas, planilha, backup. |
| API | `api/routes/` | Routers REST por módulo; erros JSON uniformes; Swagger em `/docs`. |
| Núcleo | `core/` | Configuração, banco, eventos SSE, segurança local, erros. |

### Decisões

| # | Decisão | Motivo |
|---|---|---|
| D1 | SQLAlchemy síncrono + endpoints síncronos (threadpool) | Simplicidade; uso single-user |
| D2 | Serviço de sync assíncrono no `lifespan`, 1 worker uvicorn | Exatamente uma conexão WebSocket |
| D3 | Overview baixado só quando o snapshot avança (WS ou `/api/markets`), URL versionada `?v=t` | Regra “≤ 1×/hora por mercado” e cache de borda |
| D4 | Snapshots completos mantidos por N dias (padrão 7) + rollup diário permanente (`item_daily_stat`) | Histórico local sem crescimento ilimitado |
| D5 | Histórico detalhado sob demanda, cacheado por (mercado, item, horas, snapshot) | Nunca baixar milhares de históricos |
| D6 | Rentabilidade de todas as receitas pré-calculada (`recipe_profit`) a cada snapshot/mudança de configuração | Ordenação e paginação no SQL |
| D7 | Itens customizados usam IDs negativos | Nunca colidem com IDs Blizzard |
| D8 | nginx serve o SPA e faz proxy de `/api` | Mesma origem: sem CORS |
| D9 | SSE (`/api/events`) para o navegador | Mais simples que WS; atravessa o proxy |
| D10 | Compra = canal mais barato (AH × NPC); venda = maior receita líquida (AH após taxa × NPC) | Regras distintas, conforme requisito |
| D11 | `postgresql-client` no backend | `pg_dump`/`pg_restore` para backup completo |
| D12 | UI em pt-BR; nomes de itens em inglês (fonte) | Usuário brasileiro, dados oficiais em inglês |
| D13 | Portas configuráveis (`FRONTEND_PORT`/`BACKEND_PORT`) e ligadas a 127.0.0.1 | Conflitos com outros programas locais; não expor à rede |
| D14 | `yield_qty`/quantidades em `NUMERIC` | A API publica rendimentos médios fracionários (2,5 / 3,5) |

## Fluxo de sincronização

1. Startup: lista de mercados → receitas (se ausentes ou com > 7 dias) → planilha (primeira vez) → snapshot atual. Falhas não bloqueiam a API.
2. WebSocket: `sub` no mercado ativo; `ping` a cada 30 s; sem `pong` em 15 s → reconexão com backoff exponencial + jitter (máx. 60 s).
3. Evento `snapshot` do mercado ativo, mais novo que o armazenado → download do overview → normalização → inserção → poda → recálculo de rentabilidade → alertas → evento SSE.
4. Fallback: WS desconectado → checagem de `/api/markets` a cada 10 min; WS conectado → checagem leve a cada hora (evento perdido).
5. Qualquer falha é registrada em `sync_log`; os últimos dados válidos permanecem.

## Motor financeiro

Todos os valores são **inteiros em cobre**; cálculos intermediários em `Decimal`, arredondamento half-up.

- custo por craft = Σ qtd × preço unitário de compra (+ custo adicional por craft)
- custo por item = custo por craft ÷ rendimento
- receita líquida = preço × quantidade − taxa do AH (venda ao NPC não paga taxa)
- lucro = receita líquida − custo econômico (reposição)
- margem = lucro ÷ receita líquida × 100 · ROI = lucro ÷ custo × 100
- material do inventário **nunca é gratuito**: o calculador separa custo de reposição (econômico), custo histórico de aquisição, desembolso de caixa e valor de mercado dos materiais (fabricar × vender).

### Indicador de liquidez (0–100)

Heurística documentada, sem pretensão estatística:

```
score = round(100 × (0,40·V + 0,20·S + 0,20·R + 0,20·C))
V volume      = min(1, log10(1+vol24) / log10(101))        satura em 100 vendas/24h
S oferta      = 1 / (1 + (listed / max(vol24,1)) / 2)       dias de estoque no AH
R recência    = 1 se última venda ≤ 6 h; senão exp(-(h-6)/48); 0 se nunca vendeu
C confiança   = (flowHours/24) × (1,0 commodity | 0,6 não-commodity)
```

Entradas desconhecidas (`null`) contribuem 0 — nunca são tratadas como boa notícia.

### Oportunidades

- potencial diário = lucro unitário × min(vol24 × fatia%, limite do cooldown)
- ordenação “equilíbrio” = potencial diário × liquidez/100; receitas com prejuízo sempre ficam abaixo de qualquer receita lucrativa.

## Banco de dados

Entidades: `market`, `market_configuration`, `market_snapshot`, `market_item_stat`, `item_daily_stat`, `item_history_cache`, `item`, `profession`, `recipe`, `recipe_ingredient`, `recipe_profit`, `recipe_profit_daily`, `favorite`, `material_profile`, `inventory_item`, `shopping_list`, `shopping_list_item`, `price_alert`, `farm_route`, `farm_route_material`, `farm_task`, `farm_task_log`, `farm_activity`, `farm_activity_item`, `goal`, `goal_progress`, `cooldown`, `cooldown_usage`, `user_setting`, `sync_log`.

Garantias: chaves estrangeiras, `CHECK` de quantidades/valores, unicidade de IDs externos (`recipe.external_id`), um único mercado ativo (índice parcial único), favorito com exatamente um alvo, unicidade de ingrediente por receita. Migrações aplicadas pelo entrypoint (`alembic upgrade head`) — o banco nunca é recriado.

## Frontend (`frontend/src`)

React 19 + TypeScript + Vite, Tailwind v4 com tokens CSS (tema escuro padrão, claro opcional), componentes estilo shadcn/ui sobre Radix, TanStack Query, React Router (rotas com lazy loading), React Hook Form + Zod, Recharts, Sonner (toasts), vite-plugin-pwa (Workbox: API `NetworkFirst`, ícones `CacheFirst`).

- `lib/` API client, formatação (cobre → g/s/c), tipos
- `components/ui` primitivos; `components/common.tsx` componentes de domínio (Money, ItemIcon, SalesCell, LiquidityBadge…); `components/charts`
- `layout/` sidebar, topbar (mercado, conexão, snapshot, atualizar, perfil), assinatura SSE
- `pages/` um arquivo por módulo

Gráficos: um único eixo Y por gráfico, séries com cores validadas para daltonismo (azul/laranja/verde-água), lucro/prejuízo com cores de status e sinal explícito no tooltip.

## Testes

| Suíte | Ferramenta | Cobertura |
|---|---|---|
| Domínio | pytest | moeda, arredondamento, taxas, compra × venda, NPC, rendimento fracionário, inventário, fabricar × vender, liquidez |
| Integração | pytest + MockTransport + servidor WS local | parsing por nome de campo (inclusive campos embaralhados/novos), `null`, retry, 404, payloads inválidos, WS: status/snapshot/heartbeat/reconexão/pong ausente |
| Banco/serviços | pytest + PostgreSQL real | sincronização idempotente, versão de snapshot, falha preserva dados, poda, cache de histórico, fallback local, migrações up/down |
| API | pytest + TestClient | todos os módulos, validação, erros, segurança |
| Planilha/backup | pytest | importação idempotente (planilha sintética gerada no teste), respeito a edições, JSON round-trip, checksum adulterado |
| Frontend | Vitest + RTL | formatação, Money/MoneyInput, vendas estimadas × confirmadas, paginação |
| E2E | Playwright | navegação, dashboard, AH, calculadora, farm, cooldowns, inventário, Settings, PWA, layout mobile |

Fixtures do backend são recortes de respostas reais da API (não inventadas).
