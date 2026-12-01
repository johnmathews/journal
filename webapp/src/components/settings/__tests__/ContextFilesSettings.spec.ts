import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import ContextFilesSettings from '../ContextFilesSettings.vue'
import { useAuthStore } from '@/stores/auth'
import { ApiRequestError } from '@/api/client'

const mockList = vi.fn()
const mockSave = vi.fn()
const mockDelete = vi.fn()

vi.mock('@/api/contextFiles', () => ({
  listContextFiles: (...a: unknown[]) => mockList(...a),
  saveContextFile: (...a: unknown[]) => mockSave(...a),
  deleteContextFile: (...a: unknown[]) => mockDelete(...a),
}))

const KB = 1024

function file(name: string, content: string) {
  return {
    name,
    content,
    size_bytes: new TextEncoder().encode(content).length,
    updated_at: '2026-11-27T13:05:00+00:00',
  }
}

function listing(files: ReturnType<typeof file>[], maxAccount = 100 * KB) {
  return { files, max_file_bytes: 32 * KB, max_account_bytes: maxAccount }
}

async function mountIt(opts: { demo?: boolean } = {}): Promise<VueWrapper> {
  const pinia = createPinia()
  setActivePinia(pinia)
  const auth = useAuthStore()
  auth.user = {
    id: 2,
    email: 'pepys@demo.invalid',
    display_name: 'Samuel Pepys',
    is_admin: false,
    is_active: true,
    email_verified: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    is_demo: opts.demo ?? false,
  }
  const wrapper = mount(ContextFilesSettings, {
    global: { plugins: [pinia] },
    attachTo: document.body,
  })
  await flushPromises()
  return wrapper
}

const $ = (w: VueWrapper, id: string) => w.find(`[data-testid="${id}"]`)

describe('ContextFilesSettings', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    document.body.innerHTML = ''
  })

  it('lists each file with its size, the first one open, and the account total', async () => {
    mockList.mockResolvedValue(
      listing([file('people', 'a'.repeat(10035)), file('places', 'Deptford')]),
    )
    const w = await mountIt()

    const rows = w.findAll('[data-testid="context-file-row"]')
    expect(rows).toHaveLength(2)
    expect(rows[0]!.text()).toContain('people')
    expect(rows[0]!.text()).toContain('9.8 KB')
    expect($(w, 'context-files-usage').text()).toContain(
      '9.8 KB of 100 KB used',
    )
    const editor = $(w, 'context-file-editor')
    expect((editor.element as HTMLTextAreaElement).value).toBe(
      'a'.repeat(10035),
    )
    expect(w.findAll('[data-testid="context-file-editor"]')).toHaveLength(1)
  })

  it('opens one file at a time', async () => {
    mockList.mockResolvedValue(
      listing([file('people', 'Elizabeth'), file('places', 'Deptford')]),
    )
    const w = await mountIt()

    await w.findAll('[data-testid="context-file-toggle"]')[1]!.trigger('click')

    const editors = w.findAll('[data-testid="context-file-editor"]')
    expect(editors).toHaveLength(1)
    expect((editors[0]!.element as HTMLTextAreaElement).value).toBe('Deptford')
  })

  it('saves an edited file, and Save waits for a change', async () => {
    mockList.mockResolvedValue(listing([file('people', 'Elizabeth')]))
    mockSave.mockResolvedValue(file('people', 'Elizabeth\nSir W. Pen'))
    const w = await mountIt()

    const save = $(w, 'context-file-save')
    expect(save.attributes('disabled')).toBeDefined()
    await $(w, 'context-file-editor').setValue('Elizabeth\nSir W. Pen')
    expect(save.attributes('disabled')).toBeUndefined()
    await save.trigger('click')
    await flushPromises()

    expect(mockSave).toHaveBeenCalledWith('people', 'Elizabeth\nSir W. Pen')
    expect($(w, 'context-file-saved').exists()).toBe(true)
  })

  it('refuses a file over 32 KB before sending it', async () => {
    mockList.mockResolvedValue(listing([file('glossary', 'mighty')]))
    const w = await mountIt()

    await $(w, 'context-file-editor').setValue('x'.repeat(33 * KB))

    expect($(w, 'context-file-error').text()).toBe(
      'This file is over 32 KB. Shorten it to save.',
    )
    expect($(w, 'context-file-save').attributes('disabled')).toBeDefined()
  })

  it("shows the server's message when a save fails", async () => {
    mockList.mockResolvedValue(listing([file('people', 'a')]))
    mockSave.mockRejectedValue(
      new ApiRequestError(
        400,
        'account_full',
        "An account's context files can total at most 100 KB.",
      ),
    )
    const w = await mountIt()

    await $(w, 'context-file-editor').setValue('ab')
    await $(w, 'context-file-save').trigger('click')
    await flushPromises()

    expect($(w, 'context-file-error').text()).toBe(
      "An account's context files can total at most 100 KB.",
    )
  })

  it('turns Add off when the account is full, and says why', async () => {
    mockList.mockResolvedValue(listing([file('people', 'abcd')], 4))
    const w = await mountIt()

    expect($(w, 'context-files-add').attributes('disabled')).toBeDefined()
    expect($(w, 'context-files-full').text()).toContain(
      'Shorten or delete a file to add another.',
    )
  })

  it('adds a file by name and opens it', async () => {
    mockList.mockResolvedValue(listing([file('people', 'a')]))
    mockSave.mockResolvedValue(file('navy', ''))
    const w = await mountIt()

    await $(w, 'context-files-add').trigger('click')
    const name = document.querySelector<HTMLInputElement>(
      '[data-testid="context-file-name-input"]',
    )!
    name.value = 'navy'
    name.dispatchEvent(new Event('input'))
    document
      .querySelector<HTMLButtonElement>(
        '[data-testid="context-file-add-confirm"]',
      )!
      .click()
    await flushPromises()

    expect(mockSave).toHaveBeenCalledWith('navy', '')
    const open = w
      .findAll('[data-testid="context-file-row"]')
      .find((r) => r.find('[data-testid="context-file-editor"]').exists())
    expect(open?.text()).toContain('navy')
  })

  it('refuses a name already taken, or one the server would reject', async () => {
    mockList.mockResolvedValue(listing([file('places', 'a')]))
    const w = await mountIt()
    await $(w, 'context-files-add').trigger('click')
    const name = document.querySelector<HTMLInputElement>(
      '[data-testid="context-file-name-input"]',
    )!
    const confirm = () =>
      document
        .querySelector<HTMLButtonElement>(
          '[data-testid="context-file-add-confirm"]',
        )!
        .click()
    const error = () =>
      document.querySelector('[data-testid="context-file-name-error"]')
        ?.textContent

    name.value = 'places'
    name.dispatchEvent(new Event('input'))
    confirm()
    await flushPromises()
    expect(error()).toContain(
      'You already have a file called places. Pick another name.',
    )

    name.value = 'my/files'
    name.dispatchEvent(new Event('input'))
    confirm()
    await flushPromises()
    expect(error()).toContain('Use letters, digits, spaces, _ or -')
    expect(mockSave).not.toHaveBeenCalled()
  })

  it('offers starter files when there are none', async () => {
    mockList.mockResolvedValue(listing([]))
    mockSave.mockResolvedValue(file('people', ''))
    const w = await mountIt()

    expect($(w, 'context-files-empty').text()).toContain('No context files yet')
    await $(w, 'context-files-starter-people').trigger('click')
    await flushPromises()

    expect(mockSave).toHaveBeenCalledWith('people', '')
  })

  it('deletes a file only after the confirmation', async () => {
    mockList.mockResolvedValue(
      listing([file('people', 'a'), file('places', 'b')]),
    )
    mockDelete.mockResolvedValue({ deleted: true })
    const w = await mountIt()

    await $(w, 'context-file-delete').trigger('click')
    expect(mockDelete).not.toHaveBeenCalled()
    expect(document.body.textContent).toContain(
      'Entries it has already read keep their text.',
    )
    document
      .querySelector<HTMLButtonElement>(
        '[data-testid="context-file-delete-confirm"]',
      )!
      .click()
    await flushPromises()

    expect(mockDelete).toHaveBeenCalledWith('people')
    expect(w.findAll('[data-testid="context-file-row"]')).toHaveLength(1)
  })

  it('shows a load failure', async () => {
    mockList.mockRejectedValue(new Error('Network down'))
    const w = await mountIt()

    expect($(w, 'context-files-load-error').text()).toContain('Network down')
  })

  describe('in a demo account', () => {
    it('shows the files read-only, with the lock line', async () => {
      mockList.mockResolvedValue(listing([file('people', 'Elizabeth')]))
      const w = await mountIt({ demo: true })

      expect($(w, 'context-files-locked').text()).toContain(
        'locked in the demo account',
      )
      expect($(w, 'context-file-editor').attributes('readonly')).toBeDefined()
      expect($(w, 'context-files-add').attributes('disabled')).toBeDefined()
      expect($(w, 'context-file-save').attributes('disabled')).toBeDefined()
      expect($(w, 'context-file-delete').attributes('disabled')).toBeDefined()
    })
  })

  it('keeps text typed while a save is in flight', async () => {
    mockList.mockResolvedValue(listing([file('people', 'a')]))
    let finish!: (v: unknown) => void
    mockSave.mockImplementation(() => new Promise((r) => (finish = r)))
    const w = await mountIt()

    await $(w, 'context-file-editor').setValue('ab')
    await $(w, 'context-file-save').trigger('click')
    await $(w, 'context-file-editor').setValue('abc')
    finish(file('people', 'ab'))
    await flushPromises()

    expect(
      ($(w, 'context-file-editor').element as HTMLTextAreaElement).value,
    ).toBe('abc')
    expect($(w, 'context-file-save').attributes('disabled')).toBeUndefined()
  })

  it('says why a starter file could not be added', async () => {
    mockList.mockResolvedValue(listing([]))
    mockSave.mockRejectedValue(new Error('Network down'))
    const w = await mountIt()

    await $(w, 'context-files-starter-places').trigger('click')
    await flushPromises()

    expect($(w, 'context-files-create-error').text()).toContain('Network down')
  })

  it('loads again from Try again after a failure', async () => {
    mockList.mockRejectedValueOnce(new Error('Network down'))
    mockList.mockResolvedValueOnce(listing([file('people', 'a')]))
    const w = await mountIt()

    await $(w, 'context-files-retry').trigger('click')
    await flushPromises()

    expect(w.findAll('[data-testid="context-file-row"]')).toHaveLength(1)
  })
})
