import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import type { ApplicationStatus } from '../../api'
import { DecisionPanel } from './DecisionPanel'

function renderPanel(status: ApplicationStatus, onDecide = vi.fn().mockResolvedValue(undefined)) {
  render(
    <MemoryRouter>
      <DecisionPanel application={{ status, decision: null, decision_support: null }} onDecide={onDecide} />
    </MemoryRouter>,
  )
  return onDecide
}

describe('DecisionPanel', () => {
  it.each<ApplicationStatus>(['queued_for_erp', 'erp_entering', 'decision_queued', 'erp_failed'])(
    'keeps the decision buttons disabled while %s',
    (status) => {
      renderPanel(status)
      expect(screen.getByTestId('approve-button')).toBeDisabled()
      expect(screen.getByTestId('reject-button')).toBeDisabled()
    },
  )

  it('requires a reason before rejecting', async () => {
    const onDecide = renderPanel('in_review')
    await userEvent.click(screen.getByTestId('reject-button'))
    expect(onDecide).not.toHaveBeenCalled()
    expect(screen.getByText('A reason is required to reject.')).toBeInTheDocument()
    expect(screen.getByTestId('decision-reason')).toHaveFocus()
  })

  it('approves with the trimmed reason and shows the queued state', async () => {
    const onDecide = renderPanel('in_review')
    await userEvent.type(screen.getByTestId('decision-reason'), '  Documents verified  ')
    await userEvent.click(screen.getByTestId('approve-button'))
    expect(onDecide).toHaveBeenCalledWith('approve', 'Documents verified')
    expect(await screen.findByText('Decision queued: approve')).toBeInTheDocument()
    expect(screen.getByTestId('approve-button')).toBeDisabled()
  })

  it('surfaces API errors and lets the registrar try again', async () => {
    const onDecide = renderPanel('in_review', vi.fn().mockRejectedValue(new Error('Application is not in review')))
    await userEvent.click(screen.getByTestId('approve-button'))
    expect(onDecide).toHaveBeenCalledOnce()
    expect(await screen.findByRole('alert')).toHaveTextContent('Application is not in review')
    expect(screen.getByTestId('approve-button')).toBeEnabled()
  })
})
