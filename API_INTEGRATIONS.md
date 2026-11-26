# Integrações externas

## 1. Auction House Data API — fonte principal

- Documentação: https://auctionhouse.tk.gg/data/ · Base: `https://auctionhouse.tk.gg` · sem chave
- Projeto comunitário gratuito, **sem garantia de disponibilidade**. Dados derivados da Battle.net API.
- Validado em 26/11/2026 contra a API real.

### Endpoints usados

| Endpoint | Uso no Forge Market | Frequência |
|---|---|---|
| `GET /api/markets` | descoberta dos mercados, validação do mercado ativo, detecção de snapshot novo | startup, troca de mercado, fallback (10 min sem WS), checagem horária |
| `GET /api/m/{key}?v={t}` | overview completo do mercado (≈3,3 MB, ~7.000 itens) | **só quando o snapshot avança** (≤ 1×/h) |
| `GET /api/m/{key}/item/{id}?hours=N&v={t}` | histórico horário/diário, trades, order book, siblings | sob demanda (tela do item), cache por snapshot; `hours` limitado a 1–720 |
| `GET /api/x/{id}` | comparação entre os 30 mercados | sob demanda, cache em memória de 10 min |
| `GET /api/recipes` | receitas, profissões, reagentes, preços de NPC | startup se ausentes ou com mais de 7 dias; botão manual |
| `wss://…/api/live` | eventos `status` e `snapshot` | conexão única e permanente |

### Interpretação dos dados

- Linhas compactas são lidas **pelo nome em `f` / `of`**, nunca por posição; campos novos vão para `extra` (JSONB) sem quebrar nada. Há um teste que embaralha a ordem de `f`.
- `null` = desconhecido, nunca zero (colunas nullable; a UI mostra “—” ou “sem dados”).
- `nc: 1` → não-commodity → todas as vendas estimadas (`sales_confidence = estimated_only`).
- `sure24` = vendas confirmadas (parte de `vol24`); estimadas = `vol24 − sure24`.
- `grp` define o ruleset; `ruleset_name` é sempre “Normal” e é ignorado.
- Grupos 4 (Roleplay) e 5 (Roleplay PvP) são **inferidos pela comunidade** e aparecem marcados com `*`.
- Grupo 3 (Hardcore) existe com 0 anúncios.
- `recipes[].item = null` (encantamentos) são mantidas. `qty` pode ser fracionário (rendimento médio) → `NUMERIC`.
- `vendor` (no payload de receitas) é a lista autoritativa de itens vendidos por NPC; o campo `buy` dos itens não prova que um NPC vende o item.

### Mapeamento de grupos (documentação)

| grp | Ruleset | Alliance | Horde | Blackwater |
|---|---|---:|---:|---:|
| 1 | PvP | 110 | 113 | 116 |
| 2 | Normal | 111 | 114 | 117 |
| 3 | Hardcore | 112 | 115 | 118 |
| 4 | Roleplay *(inferido)* | 119 | 120 | 121 |
| 5 | Roleplay PvP *(inferido)* | 123 | 124 | 125 |

O app não fixa chaves: o mercado ativo é guardado como (região, grp, facção) e a chave é resolvida a partir de `/api/markets`. O padrão `us-2-113` só é usado depois de validado.

### Resiliência

- Timeout de 60 s (15 s de conexão); até 3 novas tentativas com backoff exponencial para erros de rede, 429 e 5xx; 4xx não é repetido.
- Payload inválido ou incompleto é rejeitado antes de tocar o banco.
- Falhas são registradas em `sync_log`, e os dados anteriores permanecem intactos (testado).
- O histórico cai para o cache local antigo e, em último caso, para os snapshots locais.
- O WebSocket reconecta sozinho; sem ele, o fallback por consulta periódica assume.

### Atribuição

A tela *Settings › Sobre* e o rodapé da barra lateral trazem o link e o crédito para auctionhouse.tk.gg, a origem dos dados (Blizzard) e o aviso de não afiliação.

## 2. Blizzard Battle.net API — secundária e opcional

- Documentação: https://develop.battle.net/documentation
- OAuth2 *client credentials* (`POST https://oauth.battle.net/token`), token em memória no backend.
- Variáveis: `BLIZZARD_CLIENT_ID`, `BLIZZARD_CLIENT_SECRET`, `BLIZZARD_REGION` (padrão `us`), `BLIZZARD_STATIC_NAMESPACE` (padrão `static-classic-us`), `BLIZZARD_LOCALE`.
- Endpoints do Forge Market: `GET /api/integrations/blizzard/status`, `POST …/test`, `GET …/item/{id}?namespace=` (validação de item no Game Data API).
- Somente caminhos `/data/…` são permitidos. As credenciais nunca são enviadas ao navegador.
- O namespace do WoW Forever na Battle.net não foi confirmado nesta entrega (sem credenciais para testar). Por isso ele é configurável e pode ser passado por requisição.
