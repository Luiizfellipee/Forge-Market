# FORGE MARKET

**WoW Forever Profession & Auction House Intelligence**

Central local de inteligência econômica para World of Warcraft: Forever: mercado do Auction House em tempo real, rentabilidade de todas as receitas de todas as profissões, calculadora de crafting, materiais e inventário, planejador de farm com cooldowns e histórico.

Roda inteiramente no seu computador (Windows + Docker), sem login e sem hospedagem.

---

## 📘 Comece por aqui: Guia para iniciantes

> ### 👉 [Abrir o guia interativo — `docs/GUIA.html`](docs/GUIA.html)
> Dois cliques no arquivo e ele abre no navegador. Funciona offline e não precisa do app rodando.

Se você nunca usou o app ou está começando a fazer gold no WoW Forever, leia o guia antes de tudo. Ele explica em linguagem simples como instalar, usar cada tela e transformar os números em gold.

**O que tem no guia:**

| Seção | Para que serve |
|---|---|
| O que é / Instalar e abrir | Entender o Forge Market e colocá-lo para rodar pela primeira vez |
| Gold para iniciantes | Moedas (com conversor), taxa do AH, menor preço × mediana, vendas confirmadas × estimadas, liquidez |
| Tour pela tela | Clique em cada item do menu e veja o que ele faz e quando usar |
| Seu primeiro gold | Checklist de 8 passos, com o progresso salvo no navegador |
| Simulador de lucro | Mexa em custo, preço, quantidade e volume e veja se a ideia dá lucro |
| Estratégias | O que fabricar, como não inundar o mercado, fabricar × vender, cooldowns, alertas, farmar × comprar |
| Rotina diária | 15 minutos por dia para usar o app de forma eficiente |
| Onde fica cada coisa | Mapa dos arquivos do projeto e onde ficam seus dados e backups |
| Problemas comuns e Glossário | Soluções rápidas e todos os termos explicados, com busca |

---

## Requisitos

- Windows 10/11
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) instalado
- Internet (para baixar dados do mercado; a interface abre offline com os últimos dados)

## Iniciar

Dê dois cliques em **`start.bat`**. O script:

1. verifica se o Docker está instalado e em execução (tenta abrir o Docker Desktop);
2. cria o `.env` a partir de `.env.example` na primeira execução;
3. verifica se as portas estão livres;
4. sobe os containers (a primeira vez compila as imagens — alguns minutos);
5. aguarda a aplicação responder e abre o navegador.

| Endereço | O quê |
|---|---|
| http://localhost:3000 | Aplicação |
| http://localhost:8000/docs | API (Swagger) |

**Parar:** `stop.bat` — os dados são preservados (volumes Docker nunca são apagados pelos scripts).

**Backup rápido:** `backup.bat` grava um dump completo em `.\backups\`.

> **Porta ocupada?** Se outro programa já usa a 3000 ou a 8000, altere `FRONTEND_PORT` / `BACKEND_PORT` no arquivo `.env` e rode `start.bat` de novo.

### Instalar como aplicativo (PWA)

No Chrome ou Edge, abra http://localhost:3000 e clique no ícone **Instalar** na barra de endereço. O Forge Market abre em janela própria e aparece no Menu Iniciar.

## Primeira execução

Na primeira inicialização o backend, automaticamente:

1. descobre os 30 mercados em `/api/markets` e valida o mercado padrão **US · PvP · Horde (`us-2-113`)**;
2. importa todas as receitas (≈2.500, 12 profissões);
3. se existir uma planilha de farm na raiz do projeto (`farm.xlsx`, configurável em `SPREADSHEET_FILE`), importa-a uma única vez; depois a importação é feita pela tela *Settings › Importação*;
4. baixa o snapshot atual do mercado e calcula a rentabilidade de todas as receitas;
5. conecta ao WebSocket da fonte para atualizar sozinho a cada novo snapshot (≈1 por hora).

## Módulos

| Módulo | Destaques |
|---|---|
| **Dashboard** | KPIs reais, melhores oportunidades (lucro × volume × liquidez), materiais mais negociados, cooldowns, checklist, alertas |
| **Auction House** | Milhares de itens com busca, filtros e paginação no servidor; vendas confirmadas × estimadas; detalhe com gráficos, order book, transações e comparação entre os 30 mercados |
| **Professions** | Profissões descobertas dinamicamente, categorias, receitas lucrativas/prejuízo, favoritos, receitas manuais |
| **Crafting Calculator** | Custo, receita líquida após taxa, lucro, margem, ROI; 4 cenários de preço; custo de reposição × histórico × desembolso; fabricar × vender materiais; lista de compras automática |
| **Materials** | Preço AH, NPC, efetivo de compra e líquido de venda; inventário com custo de aquisição; listas de compras; alertas; comprar × farmar |
| **Farm Planner** | Checklist diário (reinicia por dia), rotas, atividades com materiais obtidos, metas com progresso, cooldowns genéricos e compartilhados |
| **History** | Preço por hora/dia, volume, disponibilidade, evolução da rentabilidade e do custo dos materiais |
| **Settings** | Mercado, taxa, estratégia de preços, sincronização e logs, aparência, perfil, backup/restauração, importação da planilha, Blizzard API, fontes e atribuição |

## Dados e atribuição

Dados de mercado e receitas: **[auctionhouse.tk.gg](https://auctionhouse.tk.gg)** ([documentação](https://auctionhouse.tk.gg/data/)) — projeto comunitário gratuito, derivado da Battle.net API, sem garantia de disponibilidade. Não afiliado nem endossado pela Blizzard Entertainment. World of Warcraft é marca registrada da Blizzard Entertainment.

Vendas são **inferidas** a partir de snapshots horários: “confirmadas” são parte do volume; o restante é estimado e conservador. Em itens não-commodity (equipamentos), todas as vendas são estimadas — a interface sempre diferencia as duas coisas.

## Blizzard API (opcional)

Não é necessária para nada essencial. Para habilitar a validação de itens pela API oficial, crie um client em https://develop.battle.net/access/clients, preencha `BLIZZARD_CLIENT_ID` e `BLIZZARD_CLIENT_SECRET` no `.env` e reinicie. As credenciais ficam somente no backend.

## Backup e restauração

*Settings › Backup*:

- **JSON de dados pessoais** — configurações, favoritos, inventário, listas, materiais, alertas, farm, metas, cooldowns e receitas manuais, com checksum SHA-256. Dados de mercado não entram (são baixados de novo).
- **Dump completo** (`pg_dump`).
- **Restaurar** aceita qualquer um dos dois; antes de restaurar, um backup de segurança é gravado automaticamente.

## Segurança do modo local

- Sem login: quem tem acesso a este computador acessa o app.
- Portas publicadas somente em `127.0.0.1`; o PostgreSQL não é exposto.
- Requisições de outros sites são bloqueadas (verificação de `Origin` e `Host`); restauração exige confirmação explícita.
- Credenciais da Blizzard nunca chegam ao navegador.

## Desenvolvimento

```bash
# Backend (testes em container, PostgreSQL real)
docker build -t forge-market-backend-dev --build-arg INSTALL_DEV=true ./backend
docker run --rm --network forge-market_internal -v "%cd%/backend:/app" \
  -e TEST_DATABASE_URL=postgresql+psycopg://forge:forge_local_only@db:5432/forge_market_test \
  --entrypoint python forge-market-backend-dev -m pytest -q

# Frontend
cd frontend
npm install
npm run dev          # http://localhost:5173 (proxy /api → localhost:8000)
npm test             # Vitest
npx playwright install chromium
npm run e2e          # Playwright contra o stack rodando (E2E_BASE_URL, padrão http://localhost:3000)
```

> No Windows, rode o Vitest a partir de um caminho com letra de unidade maiúscula (`D:\...`); com `d:\...` o Vitest 5 não resolve a própria configuração.

Mais detalhes: [ARCHITECTURE.md](ARCHITECTURE.md) · [API_INTEGRATIONS.md](API_INTEGRATIONS.md) · [PROJECT_PLAN.md](PROJECT_PLAN.md) · [CHANGELOG.md](CHANGELOG.md)
