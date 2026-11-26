import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { TooltipProvider } from '@/components/ui/overlays'
import { Delta, EmptyState, Money, MoneyInput, Pagination, SalesCell } from './common'

const wrap = (ui: React.ReactNode) => render(<TooltipProvider>{ui}</TooltipProvider>)

describe('Money', () => {
  it('renders gold, silver and copper parts', () => {
    const { container } = wrap(<Money copper={123456} />)
    expect(container.textContent).toBe('12g34s56c')
  })
  it('renders unknown as a dash and colors losses', () => {
    const { container, rerender } = wrap(<Money copper={null} />)
    expect(container.textContent).toBe('—')
    rerender(
      <TooltipProvider>
        <Money copper={-500} colorize />
      </TooltipProvider>,
    )
    expect(container.querySelector('.text-loss')).not.toBeNull()
    expect(container.textContent).toContain('−')
  })
})

describe('MoneyInput', () => {
  it('emits integer copper from g/s/c fields and null when cleared', async () => {
    const values: (number | null)[] = []
    function Harness() {
      const [v, setV] = useState<number | null>(null)
      return (
        <MoneyInput
          value={v}
          onChange={(n) => {
            values.push(n)
            setV(n)
          }}
        />
      )
    }
    wrap(<Harness />)
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('ouro'), '2')
    await user.type(screen.getByLabelText('prata'), '150') // capped at 99
    expect(values.at(-1)).toBe(2 * 10000 + 99 * 100)
    await user.clear(screen.getByLabelText('ouro'))
    await user.clear(screen.getByLabelText('prata'))
    expect(values.at(-1)).toBeNull()
  })
})

describe('SalesCell — estimated vs confirmed', () => {
  it('shows confirmed count for commodities', () => {
    const { container } = wrap(<SalesCell vol={100} sure={40} commodity />)
    expect(container.textContent).toContain('~100')
    expect(container.textContent).toContain('40 ✓')
  })
  it('never shows confirmed sales for non-commodities', () => {
    const { container } = wrap(<SalesCell vol={7} sure={3} commodity={false} />)
    expect(container.textContent).not.toContain('✓')
    expect(container.textContent).toContain('est.')
  })
  it('shows missing data explicitly', () => {
    wrap(<SalesCell vol={null} sure={null} />)
    expect(screen.getByText('sem dados')).toBeInTheDocument()
  })
})

describe('Pagination and misc', () => {
  it('pages forward and backward', async () => {
    const onPage = vi.fn()
    wrap(<Pagination page={2} pages={3} total={120} pageSize={50} onPage={onPage} />)
    expect(screen.getByText('51–100 de 120')).toBeInTheDocument()
    await userEvent.click(screen.getByLabelText('Próxima página'))
    await userEvent.click(screen.getByLabelText('Página anterior'))
    expect(onPage.mock.calls).toEqual([[3], [1]])
  })
  it('renders deltas and empty states', () => {
    const { container } = wrap(<Delta pct={-12.5} />)
    expect(container.querySelector('.text-loss')).not.toBeNull()
    wrap(<EmptyState title="Nada aqui" description="desc" />)
    expect(screen.getByText('Nada aqui')).toBeInTheDocument()
  })
})
