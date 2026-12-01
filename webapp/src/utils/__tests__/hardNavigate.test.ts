import { describe, it, expect, vi, afterEach } from 'vitest'
import { hardNavigate, reloadPage } from '../hardNavigate'

describe('hardNavigate', () => {
  const original = window.location

  afterEach(() => {
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: original,
    })
  })

  function stubLocation() {
    const stub = { assign: vi.fn(), reload: vi.fn() }
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: stub,
    })
    return stub
  }

  it('loads the path afresh under the app base URL', () => {
    const location = stubLocation()
    hardNavigate('/login?expired=1')
    expect(location.assign).toHaveBeenCalledWith('/login?expired=1')
  })

  it('reloads the current page', () => {
    const location = stubLocation()
    reloadPage()
    expect(location.reload).toHaveBeenCalled()
  })
})
