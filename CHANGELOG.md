# Changelog

## 1.0.0 — 2026-11-26

Primeira versão completa.

### Adicionado
- Integração com a Auction House Data API: mercados, overview, histórico, comparação entre mercados, receitas e WebSocket ao vivo (heartbeat, reconexão, fallback por consulta).
- Sincronização automática: download só com snapshot novo, URLs versionadas, preservação dos dados em caso de falha, log de sincronização.
- Motor financeiro em cobre inteiro: custo, receita líquida, taxa do AH, lucro, margem, ROI, compra × venda (AH/NPC), rendimento fracionário, inventário (reposição × histórico × caixa), fabricar × vender, indicador de liquidez e potencial diário limitado por cooldowns.
- Módulos: Dashboard, Auction House (+ detalhe do item), Professions, Crafting Calculator, Materials (catálogo, inventário, listas de compras, alertas), Farm Planner (checklist diário, rotas, atividades, metas, cooldowns), History, Settings.
- Importador idempotente de planilhas de farm (.xlsx com abas Checklist, Rentabilidade e Materiais), automático na primeira execução e manual pela interface.
- Backup e restauração: JSON de dados pessoais com checksum, dump completo do PostgreSQL e backup de segurança antes de restaurar.
- Integração opcional com a Blizzard API (OAuth2 client credentials).
- PWA instalável e funcionamento offline com os últimos dados.
- Docker Compose (PostgreSQL com volume persistente, backend FastAPI, frontend nginx) e scripts `start.bat` / `stop.bat` / `backup.bat`.
- Testes: 68 pytest, 15 Vitest e 14 Playwright E2E.
