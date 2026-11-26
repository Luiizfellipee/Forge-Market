import { expect, test, type Page } from '@playwright/test'

const SHOTS = 'e2e/screenshots'

async function noPageErrors(page: Page) {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  return errors
}

test.describe('navigation', () => {
  const pages = [
    { link: 'Dashboard', heading: 'Dashboard', shot: 'dashboard' },
    { link: 'Auction House', heading: 'Auction House', shot: 'auction-house' },
    { link: 'Professions', heading: 'Professions', shot: 'professions' },
    { link: 'Crafting Calculator', heading: 'Crafting Calculator', shot: 'crafting' },
    { link: 'Materials', heading: 'Materials', shot: 'materials' },
    { link: 'Farm Planner', heading: 'Farm Planner', shot: 'farm' },
    { link: 'History', heading: 'History', shot: 'history' },
    { link: 'Settings', heading: 'Settings', shot: 'settings' },
  ]
  test('every sidebar module opens without errors', async ({ page }) => {
    const errors = await noPageErrors(page)
    await page.goto('/')
    for (const p of pages) {
      await page.getByRole('navigation', { name: 'Navegação principal' }).getByRole('link', { name: p.link }).click()
      await expect(page.getByRole('heading', { level: 1, name: p.heading })).toBeVisible()
      await page.waitForLoadState('networkidle')
      await page.screenshot({ path: `${SHOTS}/${p.shot}.png` })
    }
    expect(errors).toEqual([])
  })

  test('top bar shows market, connection and snapshot', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('header')).toContainText('us-2-113')
    await expect(page.locator('header')).toContainText(/Ao vivo|Reconectando|Sincronizando|Conectando/)
    await expect(page.getByRole('button', { name: 'Atualizar mercado' })).toBeVisible()
  })
})

test.describe('dashboard', () => {
  test('shows real KPIs and opportunities', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByText('Itens monitorados')).toBeVisible()
    await expect(page.getByText('Melhores oportunidades')).toBeVisible()
    const rows = page.locator('table tbody tr')
    await expect(rows.first()).toBeVisible()
    // sort selector re-queries the backend
    await page.getByLabel('Ordenar oportunidades').selectOption('margin')
    await expect(rows.first()).toBeVisible()
  })
})

test.describe('auction house', () => {
  test('search, filter, open item detail and history tabs', async ({ page }) => {
    await page.goto('/auction-house')
    await page.getByLabel('Buscar item').fill('Arcanite Bar')
    const row = page.locator('table tbody tr', { hasText: 'Arcanite Bar' }).first()
    await expect(row).toBeVisible()
    await row.click()
    await expect(page.getByRole('heading', { level: 1, name: 'Arcanite Bar' })).toBeVisible()
    await expect(page.getByText('Preço por hora')).toBeVisible()
    await page.getByRole('tab', { name: 'Order book' }).click()
    await expect(page.getByText('Order book atual')).toBeVisible()
    await page.getByRole('tab', { name: 'Transações' }).click()
    await expect(page.getByText('Transações inferidas')).toBeVisible()
    await page.screenshot({ path: `${SHOTS}/item-detail.png` })
  })

  test('filters by item type on the server', async ({ page }) => {
    await page.goto('/auction-house')
    await page.getByLabel('Tipo de item').selectOption('false')
    await expect(page.locator('table tbody tr').first()).toContainText(/est\.|sem dados|~/)
  })
})

test.describe('crafting calculator', () => {
  test('calculates a recipe end-to-end', async ({ page }) => {
    await page.goto('/crafting')
    await page.getByLabel('Buscar receita').fill('Sulfuric Acid')
    await page.getByRole('button', { name: /Sulfuric Acid/ }).first().click()
    await page.getByLabel('Quantidade').fill('20')
    await expect(page.getByText('Comparação de preços de venda')).toBeVisible()
    await expect(page.getByRole('cell', { name: 'Menor preço anunciado' })).toBeVisible()
    await expect(page.locator('table', { hasText: 'Ingrediente' })).toContainText('Pyrite')
    await expect(page.getByText(/20\s*crafts/)).toBeVisible()
    await expect(page.getByText('Fabricar × vender materiais', { exact: true })).toBeVisible()
    await page.screenshot({ path: `${SHOTS}/crafting-calc.png`, fullPage: true })
  })
})

test.describe('farm planner', () => {
  test('creates, completes and deletes a checklist task', async ({ page }) => {
    const NAME = `E2E tarefa ${Date.now()}`
    await page.goto('/farm')
    await page.getByRole('button', { name: 'Tarefa' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Atividade').fill(NAME)
    await dialog.getByLabel('Minutos').fill('15')
    await dialog.getByRole('button', { name: 'Salvar' }).click()
    const item = page.locator('div.flex-wrap', { hasText: NAME }).filter({ has: page.getByRole('combobox', { name: 'Status' }) }).last()
    await expect(page.getByText(NAME)).toBeVisible()
    await item.getByLabel('Marcar como feito').click()
    await expect(item.getByLabel('Desmarcar')).toBeVisible()
    await item.getByLabel('Excluir').click()
    await page.getByRole('alertdialog').getByRole('button', { name: 'Excluir' }).click()
    await expect(page.getByText(NAME)).toHaveCount(0)
  })

  test('cooldown: create, use and delete', async ({ page }) => {
    await page.goto('/farm?tab=cooldowns')
    await page.getByRole('button', { name: 'Novo cooldown' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Nome').fill('E2E cooldown')
    await dialog.getByLabel('Duração (horas)').fill('2')
    await dialog.getByRole('button', { name: 'Salvar' }).click()
    const card = page.locator('div.rounded-lg', { hasText: 'E2E cooldown' }).filter({ has: page.getByRole('button', { name: 'Usei agora' }) }).first()
    await expect(card).toContainText('Disponível')
    await card.getByRole('button', { name: 'Usei agora' }).click()
    await expect(card).toContainText(/1h 5\dm|2h 00m|1h \d\dm/)
    await card.getByLabel('Excluir').click()
    await page.getByRole('alertdialog').getByRole('button', { name: 'Excluir' }).click()
    await expect(page.getByText('E2E cooldown')).toHaveCount(0)
  })

  test('routes tab opens', async ({ page }) => {
    await page.goto('/farm?tab=routes')
    await expect(page.getByRole('button', { name: 'Nova rota' })).toBeVisible()
  })
})

test.describe('materials', () => {
  test('inventory add and remove', async ({ page }) => {
    await page.goto('/materials?tab=inventory')
    await page.getByRole('button', { name: 'Adicionar' }).first().click()
    const dialog = page.getByRole('dialog')
    await dialog.getByPlaceholder('Buscar item por nome ou ID…').fill('Empty Vial')
    await page.getByRole('button', { name: /Empty Vial/ }).first().click()
    await dialog.getByLabel('Quantidade').fill('3')
    await dialog.getByRole('button', { name: 'Salvar' }).click()
    const row = page.locator('tr', { hasText: 'Empty Vial' })
    await expect(row).toBeVisible()
    await row.getByLabel('Excluir').click()
    await page.getByRole('alertdialog').getByRole('button', { name: 'Remover' }).click()
    await expect(page.locator('tr', { hasText: 'Empty Vial' })).toHaveCount(0)
  })
})

test.describe('settings and info', () => {
  test('about tab shows data source attribution', async ({ page }) => {
    await page.goto('/settings?tab=about')
    await expect(page.getByRole('link', { name: /Auction House Data API/ })).toHaveAttribute('href', 'https://auctionhouse.tk.gg')
    await expect(page.getByText(/Não afiliado nem endossado pela Blizzard/)).toBeVisible()
  })

  test('market tab lists discovered markets', async ({ page }) => {
    await page.goto('/settings?tab=market')
    await expect(page.getByText(/Mercados descobertos \(30\)/)).toBeVisible()
  })

  test('PWA manifest and service worker', async ({ page }) => {
    await page.goto('/')
    const manifest = await page.request.get('/manifest.webmanifest')
    expect(manifest.ok()).toBeTruthy()
    expect((await manifest.json()).name).toContain('Forge Market')
    const registered = await page.evaluate(async () => {
      if (!('serviceWorker' in navigator)) return false
      const reg = await navigator.serviceWorker.ready
      return !!reg.active
    })
    expect(registered).toBe(true)
  })
})
