import { ref, computed } from 'vue'
import { defineStore } from 'pinia'
import {
  deleteContextFile,
  listContextFiles,
  saveContextFile,
  type ContextFileItem,
} from '@/api/contextFiles'

// The server's limits, used until the first load answers with its own.
const DEFAULT_MAX_FILE_BYTES = 32 * 1024
const DEFAULT_MAX_ACCOUNT_BYTES = 100 * 1024

// Mirrors the server's rule (db/context_file_repository.py): 1–48 ASCII letters, digits,
// spaces, `_` or `-`, starting with a letter or digit, no trailing space.
const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9 _-]{0,47}$/

/** Size in UTF-8 bytes, the unit the server's caps count. */
export function byteLength(text: string): number {
  return new TextEncoder().encode(text).length
}

/** "9.8 KB", "32 KB": one decimal, dropped when it is zero. */
export function formatKb(bytes: number): string {
  const kb = Math.round((bytes / 1024) * 10) / 10
  return `${kb} KB`
}

export function isValidFileName(name: string): boolean {
  return NAME_RE.test(name) && name === name.trimEnd()
}

function byName(a: ContextFileItem, b: ContextFileItem): number {
  return a.name < b.name ? -1 : a.name > b.name ? 1 : 0
}

export const useContextFilesStore = defineStore('contextFiles', () => {
  const files = ref<ContextFileItem[]>([])
  const maxFileBytes = ref(DEFAULT_MAX_FILE_BYTES)
  const maxAccountBytes = ref(DEFAULT_MAX_ACCOUNT_BYTES)
  const loaded = ref(false)
  const loading = ref(false)
  const loadError = ref<string | null>(null)

  const usedBytes = computed(() =>
    files.value.reduce((sum, f) => sum + f.size_bytes, 0),
  )
  const accountFull = computed(() => usedBytes.value >= maxAccountBytes.value)

  async function load(): Promise<void> {
    loading.value = true
    loadError.value = null
    try {
      const resp = await listContextFiles()
      files.value = [...resp.files].sort(byName)
      maxFileBytes.value = resp.max_file_bytes
      maxAccountBytes.value = resp.max_account_bytes
      loaded.value = true
    } catch (e) {
      loadError.value = e instanceof Error ? e.message : 'Could not load files'
    } finally {
      loading.value = false
    }
  }

  /** Create or replace a file. Throws the server's error unchanged. */
  async function save(name: string, content: string): Promise<void> {
    const saved = await saveContextFile(name, content)
    files.value = [...files.value.filter((f) => f.name !== name), saved].sort(
      byName,
    )
  }

  async function remove(name: string): Promise<void> {
    await deleteContextFile(name)
    files.value = files.value.filter((f) => f.name !== name)
  }

  /** Names are case-sensitive on the server, so they are here. */
  function hasFile(name: string): boolean {
    return files.value.some((f) => f.name === name)
  }

  return {
    files,
    maxFileBytes,
    maxAccountBytes,
    loaded,
    loading,
    loadError,
    usedBytes,
    accountFull,
    load,
    save,
    remove,
    hasFile,
  }
})
