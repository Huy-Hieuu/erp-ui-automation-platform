import { describe, expect, it } from 'vitest'
import type { StepOutcome } from '../api'
import { phaseProgress, stepLabel, stepPhase, type PhaseProgress } from './robot'

const steps = (...pairs: [string, StepOutcome][]) => pairs.map(([step, outcome]) => ({ step, outcome }))
const states = (result: PhaseProgress[]) => result.map((phase) => phase.state)

describe('stepLabel', () => {
  it('names the steps the robot records', () => {
    expect(stepLabel('find_existing')).toBe('Search ERP')
    expect(stepLabel('shareholder_2:check')).toBe('Check shareholder 2 saved')
    expect(stepLabel('relogin')).toBe('Re-login')
    expect(stepLabel('some_new_step')).toBe('Some new step')
  })
})

describe('stepPhase', () => {
  it('groups checks and corrections with their phase and leaves recovery steps out', () => {
    expect(stepPhase('create:check')).toBe('create')
    expect(stepPhase('correct')).toBe('read_back')
    expect(stepPhase('shareholder_3')).toBe('shareholders')
    expect(stepPhase('relogin')).toBeNull()
    expect(stepPhase('retry')).toBeNull()
  })
})

describe('phaseProgress', () => {
  const register = 'erp.register_application'

  it('marks the phase after the last finished step as active', () => {
    const result = phaseProgress(register, steps(['find_existing', 'ok'], ['create', 'ok']), 'running')
    expect(states(result)).toEqual(['done', 'done', 'active', 'pending', 'pending'])
  })

  it('keeps the shareholders phase open while more may follow', () => {
    const result = phaseProgress(
      register,
      steps(['find_existing', 'ok'], ['create', 'ok'], ['read_back', 'ok'], ['shareholder_1', 'ok']),
      'running',
    )
    expect(states(result)).toEqual(['done', 'done', 'done', 'active', 'pending'])
  })

  it('shows a busy-page retry on the phase it happened in, also across a re-login', () => {
    const retried = steps(['find_existing', 'ok'], ['create', 'retry'])
    expect(states(phaseProgress(register, retried, 'running'))).toEqual(['done', 'retrying', 'pending', 'pending', 'pending'])
    const relogged = [...retried, { step: 'relogin', outcome: 'ok' as const }]
    expect(states(phaseProgress(register, relogged, 'running'))).toEqual(['done', 'retrying', 'pending', 'pending', 'pending'])
  })

  it('marks where a failed job broke', () => {
    const result = phaseProgress(register, steps(['find_existing', 'ok'], ['create', 'error']), 'failed')
    expect(states(result)).toEqual(['done', 'failed', 'pending', 'pending', 'pending'])
  })

  it('treats a job that ran out of retries as failed in that phase', () => {
    const result = phaseProgress(register, steps(['find_existing', 'ok'], ['create', 'retry'], ['retry', 'ok']), 'dead')
    expect(states(result)).toEqual(['done', 'failed', 'pending', 'pending', 'pending'])
  })

  it('completes every phase once the job succeeded', () => {
    expect(states(phaseProgress('erp.record_decision', [], 'succeeded'))).toEqual(['done', 'done', 'done'])
  })

  it('starts a queued job at the first phase', () => {
    expect(states(phaseProgress('erp.record_decision', [], 'queued'))).toEqual(['pending', 'pending', 'pending'])
    expect(states(phaseProgress('erp.record_decision', [], 'running'))).toEqual(['active', 'pending', 'pending'])
  })
})
