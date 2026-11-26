# FORGE MARKET — Project Plan

WoW Forever Profession & Auction House Intelligence. Aplicação local, single-user, executada via Docker no Windows.

## Status das fases

| Fase | Descrição | Status | Testes |
|---|---|---|---|
| 1 | Investigar e validar APIs | ✅ | Endpoints e WebSocket testados ao vivo |
| 2 | Estruturar projeto e banco | ✅ | Migração up/down testada |
| 3 | Integração e sincronização | ✅ | `test_integration_tkgg.py`, `test_sync.py` |
| 4 | Interface e Dashboard | ✅ | E2E navegação/dashboard |
| 5 | Auction House e histórico | ✅ | API + E2E |
| 6 | Profissões e receitas | ✅ | API |
| 7 | Crafting Calculator | ✅ | `test_domain.py`, API, E2E |
| 8 | Materials e Inventory | ✅ | API + E2E |
| 9 | Farm Planner e Cooldowns | ✅ | API + E2E |
| 10 | Configurações e importação da planilha | ✅ | `test_import_backup.py` |
| 11 | PWA, Docker e instalação no Windows | ✅ | E2E PWA/service worker; stack testado via compose |
| 12 | Testes, correções e documentação | ✅ | 68 pytest · 15 Vitest · 14 Playwright, todos passando |

## Critérios de aceitação

- [x] A aplicação inicia no Windows (`start.bat`)
- [x] O PostgreSQL persiste os dados (volume `forge_pgdata`; scripts nunca removem volumes)
- [x] A configuração de mercado funciona (validada contra `/api/markets`)
- [x] Os mercados são descobertos pela API (30)
- [x] Os preços reais são carregados (snapshot `us-2-113`, ~7.000 itens)
- [x] As receitas são importadas (2.493)
- [x] Todas as profissões presentes na fonte são identificadas (12, dinamicamente)
- [x] Os materiais possuem preços e históricos
- [x] A calculadora funciona
- [x] Os cálculos monetários foram testados
- [x] O sistema diferencia vendas estimadas e confirmadas
- [x] O histórico é armazenado (snapshots + rollup diário + rentabilidade diária)
- [x] A atualização automática funciona (WebSocket conectado; snapshot ingerido sem intervenção)
- [x] O Dashboard apresenta informações reais
- [x] O Farm Planner funciona
- [x] Os cooldowns persistem
- [x] A planilha pode ser importada
- [x] O PWA pode ser instalado (manifest + service worker verificados no E2E)
- [x] O backup e a restauração funcionam
- [x] Os testes principais passam
- [x] A documentação está completa
- [x] A inicialização está documentada e automatizada

## Fase 1 — Resultado da investigação (2026-11-26)

- `us-2-113` confirmado: `grp=1` (PvP), `faction=horde`.
- `ruleset_name` é “Normal” em todas as casas → ignorado; o ruleset vem de `grp`.
- `f` atual: 20 campos (`ask … lastSoldP`); 5.565 de 6.958 itens são não-commodity.
- `/api/recipes`: 2.493 receitas, 12 profissões, 183 sem item (encantamentos), `qty` fracionário em 5 receitas.
- WebSocket: `status` na conexão; `ping` → `pong`.


## Problemas encontrados e corrigidos durante o desenvolvimento

- O índice `lower('name')` foi gerado como literal pelo autogenerate → corrigido para `lower(name)`.
- Rotas 204 com `from __future__ import annotations` quebravam o FastAPI → `response_model=None`.
- O ranking inicial priorizava itens que não vendem → a ordenação passou a usar potencial diário × liquidez, com limite pelo cooldown.
- O rótulo `:wait_docker` dentro de um bloco `if` no `start.bat` (inválido no cmd) → reestruturado.
- Os rótulos de formulário não estavam associados aos campos (acessibilidade; achado pelo E2E) → `Field` injeta `id`/`htmlFor`.
- Tabelas largas empurravam o layout → `min-width: 0` em filhos de grid.
- A porta 3000 estava ocupada por outro app nesta máquina → as portas ficaram configuráveis em `.env`, e o `start.bat` detecta o conflito.

## Limitações conhecidas

- Vendas são inferidas pela fonte (piso conservador), não reportadas pela Blizzard.
- O namespace do WoW Forever na Blizzard API não foi verificado (sem credenciais); a integração é opcional e configurável.
- Sem internet, o app abre com os últimos dados, mas não atualiza o mercado.
