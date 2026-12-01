import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import {
  useContextFilesStore,
  byteLength,
  formatKb,
  isValidFileName,
} from '../contextFiles'

const mockList = vi.fn()
const mockSave = vi.fn()
const mockDelete = vi.fn()

vi.mock('@/api/contextFiles', () => ({
  listContextFiles: (...a: unknown[]) => mockList(...a),
  saveContextFile: (...a: unknown[]) => mockSave(...a),
  deleteContextFile: (...a: unknown[]) => mockDelete(...a),
}))

function file(name: string, content: string) {
  return {
    name,
    content,
    size_bytes: new TextEncoder().encode(content).length,
    updated_at: '2026-12-01T19:00:00+00:00',
  }
}

describe('context files store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('loads the files and the limits', async () => {
    mockList.mockResolvedValue({
      files: [file('people', 'abc'), file('places', 'de')],
      max_file_bytes: 1000,
      max_account_bytes: 5,
    })
    const store = useContextFilesStore()

    await store.load()

    expect(store.loaded).toBe(true)
    expect(store.files.map((f) => f.name)).toEqual(['people', 'places'])
    expect(store.maxFileBytes).toBe(1000)
    expect(store.usedBytes).toBe(5)
    expect(store.accountFull).toBe(true)
  })

  it('keeps the error when loading fails', async () => {
    mockList.mockRejectedValue(new Error('boom'))
    const store = useContextFilesStore()

    await store.load()

    expect(store.loadError).toBe('boom')
    expect(store.loaded).toBe(false)
  })

  it('adds a saved file in name order, and replaces one with the same name', async () => {
    mockList.mockResolvedValue({
      files: [file('people', 'a'), file('topics', 'b')],
      max_file_bytes: 1000,
      max_account_bytes: 5000,
    })
    const store = useContextFilesStore()
    await store.load()

    mockSave.mockResolvedValueOnce(file('places', 'xyz'))
    await store.save('places', 'xyz')
    mockSave.mockResolvedValueOnce(file('people', 'longer'))
    await store.save('people', 'longer')

    expect(mockSave).toHaveBeenCalledWith('places', 'xyz')
    expect(store.files.map((f) => [f.name, f.content])).toEqual([
      ['people', 'longer'],
      ['places', 'xyz'],
      ['topics', 'b'],
    ])
    expect(store.hasFile('places')).toBe(true)
    expect(store.hasFile('Places')).toBe(false)
  })

  it('lets a failed save throw and leaves the list alone', async () => {
    mockList.mockResolvedValue({
      files: [file('people', 'a')],
      max_file_bytes: 1000,
      max_account_bytes: 5000,
    })
    const store = useContextFilesStore()
    await store.load()
    mockSave.mockRejectedValue(new Error('account_full'))

    await expect(store.save('places', 'x')).rejects.toThrow('account_full')
    expect(store.files).toHaveLength(1)
  })

  it('removes a deleted file', async () => {
    mockList.mockResolvedValue({
      files: [file('people', 'a'), file('places', 'b')],
      max_file_bytes: 1000,
      max_account_bytes: 5000,
    })
    mockDelete.mockResolvedValue({ deleted: true })
    const store = useContextFilesStore()
    await store.load()

    await store.remove('people')

    expect(mockDelete).toHaveBeenCalledWith('people')
    expect(store.files.map((f) => f.name)).toEqual(['places'])
  })
})

describe('context file helpers', () => {
  it('counts UTF-8 bytes, as the server does', () => {
    expect(byteLength('abc')).toBe(3)
    expect(byteLength('£')).toBe(2)
    expect(byteLength('— é')).toBe(6)
  })

  it('formats sizes in KB with one decimal', () => {
    expect(formatKb(0)).toBe('0 KB')
    expect(formatKb(10035)).toBe('9.8 KB')
    expect(formatKb(32768)).toBe('32 KB')
    expect(formatKb(102400)).toBe('100 KB')
  })

  it('accepts the names the server accepts', () => {
    expect(isValidFileName('people')).toBe(true)
    expect(isValidFileName('the navy')).toBe(true)
    expect(isValidFileName('2026_trips-x')).toBe(true)
    expect(isValidFileName('a'.repeat(48))).toBe(true)
    expect(isValidFileName('')).toBe(false)
    expect(isValidFileName(' people')).toBe(false)
    expect(isValidFileName('people ')).toBe(false)
    expect(isValidFileName('-people')).toBe(false)
    expect(isValidFileName('a'.repeat(49))).toBe(false)
    expect(isValidFileName('café')).toBe(false)
    expect(isValidFileName('a/b')).toBe(false)
  })
})
