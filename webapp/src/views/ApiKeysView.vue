<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { apiFetch, ApiRequestError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import LockLine from '@/components/LockLine.vue'
import type {
  ApiKey,
  ApiKeyCreatedResponse,
  ApiKeyListResponse,
} from '@/types/auth'

// A demo login is shared, and a key would outlive the visit: the server
// refuses to create or revoke one (403 demo_locked). The page stays, locked.
const authStore = useAuthStore()
const isDemo = computed(() => authStore.isDemo)

const keys = ref<ApiKey[]>([])
const loading = ref(false)
const error = ref<string | null>(null)

// Create form state
const showCreateForm = ref(false)
const newKeyName = ref('')
const newKeyExpiry = ref('')
const creating = ref(false)

function cancelCreate() {
  showCreateForm.value = false
  newKeyName.value = ''
  newKeyExpiry.value = ''
}

// Newly created key (shown once)
const createdKey = ref<ApiKeyCreatedResponse | null>(null)
const copiedKey = ref(false)

onMounted(async () => {
  await loadKeys()
})

async function loadKeys() {
  loading.value = true
  error.value = null
  try {
    const response = await apiFetch<ApiKeyListResponse>('/api/auth/api-keys')
    keys.value = response.items
  } catch (e) {
    error.value =
      e instanceof ApiRequestError ? e.message : 'Failed to load API keys'
  } finally {
    loading.value = false
  }
}

// A key works until it is revoked or its expiry passes. The server lists
// every key, so the page splits them.
function hasExpired(key: ApiKey): boolean {
  return key.expires_at !== null && new Date(key.expires_at) <= new Date()
}
const activeKeys = computed(() =>
  keys.value.filter((k) => !k.revoked_at && !hasExpired(k)),
)
const inactiveKeys = computed(() =>
  keys.value.filter((k) => k.revoked_at || hasExpired(k)),
)

// A `<input type="date">` value ("YYYY-MM-DD") for today, in the browser's zone.
function localDateString(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

const minExpiryDate = computed(() =>
  showCreateForm.value ? localDateString(new Date()) : '',
)

// The server wants an instant with a time zone (#40). A key set to expire on a
// date stays valid until the end of that day in the user's own time zone.
function endOfLocalDay(date: string): string {
  const [y, m, d] = date.split('-').map(Number)
  return new Date(y, m - 1, d, 23, 59, 59).toISOString()
}

async function createKey() {
  creating.value = true
  error.value = null
  try {
    const body: Record<string, string> = { name: newKeyName.value }
    if (newKeyExpiry.value) {
      body.expires_at = endOfLocalDay(newKeyExpiry.value)
    }
    const result = await apiFetch<ApiKeyCreatedResponse>('/api/auth/api-keys', {
      method: 'POST',
      body: JSON.stringify(body),
    })
    createdKey.value = result
    copiedKey.value = false
    showCreateForm.value = false
    newKeyName.value = ''
    newKeyExpiry.value = ''
    await loadKeys()
  } catch (e) {
    error.value =
      e instanceof ApiRequestError ? e.message : 'Failed to create API key'
  } finally {
    creating.value = false
  }
}

async function revokeKey(id: number) {
  if (
    !confirm(
      'Are you sure you want to revoke this API key? This cannot be undone.',
    )
  ) {
    return
  }
  error.value = null
  try {
    await apiFetch(`/api/auth/api-keys/${id}`, { method: 'DELETE' })
    // Re-read the list: the server keeps revoked keys, and the page should
    // show what it holds rather than drop the row and have it reappear later.
    await loadKeys()
  } catch (e) {
    error.value =
      e instanceof ApiRequestError ? e.message : 'Failed to revoke API key'
  }
}

async function copyToClipboard(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    copiedKey.value = true
    setTimeout(() => {
      copiedKey.value = false
    }, 2000)
  } catch {
    // Fallback: select text for manual copy
  }
}

function formatDate(dateStr: string | null): string {
  if (!dateStr) return 'Never'
  return new Date(dateStr).toLocaleDateString('en-GB', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}
</script>

<template>
  <div data-testid="api-keys-page" class="max-w-6xl mx-auto">
    <div class="sm:flex sm:justify-between sm:items-start gap-6 mb-8">
      <div>
        <h1
          class="text-2xl md:text-3xl text-gray-800 dark:text-gray-100 font-bold"
        >
          API Keys
        </h1>
        <p
          data-testid="api-keys-intro"
          class="mt-2 max-w-xl text-sm text-gray-600 dark:text-gray-300"
        >
          Keys let MCP clients and scripts use your journal on your behalf. A
          new key is shown once, so copy it when you create it.
        </p>
      </div>
      <button
        v-if="!showCreateForm"
        class="btn shrink-0 bg-accent-500 hover:bg-accent-600 text-white mt-4 sm:mt-0 disabled:opacity-50 disabled:cursor-not-allowed"
        :disabled="isDemo"
        data-testid="api-keys-generate"
        @click="showCreateForm = true"
      >
        Generate New Key
      </button>
    </div>

    <LockLine
      v-if="isDemo"
      size="md"
      class="-mt-4 mb-6"
      data-testid="api-keys-locked"
    >
      API keys are locked in the demo account. In your own account, create a key
      here to connect an MCP client.
    </LockLine>

    <!-- Error message -->
    <div
      v-if="error"
      class="mb-4 rounded-lg bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-700/60 px-4 py-3 text-sm text-error-ink"
    >
      {{ error }}
    </div>

    <!-- Newly created key alert -->
    <div
      v-if="createdKey"
      class="mb-6 rounded-2xl bg-green-50 dark:bg-green-900/20 border border-green-200 dark:border-green-700/60 p-4"
    >
      <div class="flex items-start">
        <svg
          class="h-5 w-5 text-green-600 dark:text-green-400 mt-0.5 shrink-0"
          fill="none"
          viewBox="0 0 24 24"
          stroke-width="2"
          stroke="currentColor"
        >
          <path
            stroke-linecap="round"
            stroke-linejoin="round"
            d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z"
          />
        </svg>
        <div class="ml-3 flex-1">
          <p class="text-sm font-medium text-green-800 dark:text-green-300">
            API key created: {{ createdKey.name }}
          </p>
          <p class="mt-1 text-sm text-green-700 dark:text-green-400">
            Copy this key now. You won't be able to see it again.
          </p>
          <div class="mt-3 flex items-center space-x-2">
            <code
              class="flex-1 block bg-white dark:bg-gray-800 rounded-lg px-3 py-2 text-sm font-mono text-gray-800 dark:text-gray-100 border border-green-200 dark:border-green-700/60 break-all"
            >
              {{ createdKey.key }}
            </code>
            <button
              class="btn-sm bg-green-600 hover:bg-green-700 text-white shrink-0"
              @click="copyToClipboard(createdKey.key)"
            >
              {{ copiedKey ? 'Copied!' : 'Copy' }}
            </button>
          </div>
          <button
            class="mt-2 text-sm text-green-600 dark:text-green-400 hover:underline"
            @click="createdKey = null"
          >
            Dismiss
          </button>
        </div>
      </div>
    </div>

    <!-- Create form -->
    <div
      v-if="showCreateForm"
      class="mb-6 rounded-2xl bg-white dark:bg-gray-800 shadow-sm p-5"
    >
      <h2 class="text-lg font-semibold text-gray-800 dark:text-gray-100 mb-4">
        Generate New API Key
      </h2>
      <form class="space-y-4" @submit.prevent="createKey">
        <div>
          <label
            for="key-name"
            class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
          >
            Key Name
          </label>
          <input
            id="key-name"
            v-model="newKeyName"
            type="text"
            class="form-input w-full sm:w-80"
            placeholder="e.g. MCP server, CI pipeline"
            required
          />
        </div>
        <div>
          <label
            for="key-expiry"
            class="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
          >
            Expiry Date
            <span class="text-gray-600 dark:text-gray-300 font-normal"
              >(optional)</span
            >
          </label>
          <input
            id="key-expiry"
            v-model="newKeyExpiry"
            type="date"
            :min="minExpiryDate"
            class="form-input w-full sm:w-80"
          />
        </div>
        <div class="flex items-center space-x-3">
          <button
            type="submit"
            class="btn bg-accent-500 hover:bg-accent-600 text-white disabled:opacity-50 disabled:cursor-not-allowed"
            :disabled="creating || !newKeyName.trim()"
          >
            <svg
              v-if="creating"
              class="animate-spin -ml-1 mr-2 h-4 w-4 text-white"
              xmlns="http://www.w3.org/2000/svg"
              fill="none"
              viewBox="0 0 24 24"
            >
              <circle
                class="opacity-25"
                cx="12"
                cy="12"
                r="10"
                stroke="currentColor"
                stroke-width="4"
              />
              <path
                class="opacity-75"
                fill="currentColor"
                d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
              />
            </svg>
            {{ creating ? 'Creating...' : 'Create Key' }}
          </button>
          <button
            type="button"
            class="btn border-gray-200 dark:border-gray-700/60 hover:border-gray-300 dark:hover:border-gray-600 text-gray-600 dark:text-gray-300"
            @click="cancelCreate"
          >
            Cancel
          </button>
        </div>
      </form>
    </div>

    <!-- Keys table -->
    <div class="rounded-2xl bg-white dark:bg-gray-800 shadow-sm">
      <div v-if="loading" class="p-8 text-center">
        <svg
          class="animate-spin h-6 w-6 mx-auto text-accent-fg"
          xmlns="http://www.w3.org/2000/svg"
          fill="none"
          viewBox="0 0 24 24"
        >
          <circle
            class="opacity-25"
            cx="12"
            cy="12"
            r="10"
            stroke="currentColor"
            stroke-width="4"
          />
          <path
            class="opacity-75"
            fill="currentColor"
            d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"
          />
        </svg>
      </div>

      <div v-else-if="keys.length === 0" class="p-8 text-center">
        <p
          class="text-sm text-gray-600 dark:text-gray-300"
          data-testid="api-keys-empty"
        >
          {{
            isDemo
              ? 'No API keys.'
              : 'No API keys yet. Generate one to get started.'
          }}
        </p>
      </div>

      <p
        v-else-if="activeKeys.length === 0"
        data-testid="api-keys-active-empty"
        class="p-8 text-center text-sm text-gray-600 dark:text-gray-300"
      >
        No working keys. Generate one to connect a client.
      </p>

      <div v-else class="overflow-x-auto">
        <table data-testid="api-keys-active" class="w-full table-auto">
          <thead>
            <tr
              class="text-xs uppercase text-gray-600 dark:text-gray-300 border-b border-gray-100 dark:border-gray-700/60"
            >
              <th class="px-5 py-3 text-left font-semibold">Name</th>
              <th class="px-5 py-3 text-left font-semibold">Prefix</th>
              <th class="px-5 py-3 text-left font-semibold">Created</th>
              <th class="px-5 py-3 text-left font-semibold">Last used</th>
              <th class="px-5 py-3 text-left font-semibold">Expires</th>
              <th class="px-5 py-3"><span class="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody class="text-sm">
            <tr
              v-for="key in activeKeys"
              :key="key.id"
              :data-testid="`api-key-row-${key.id}`"
              class="border-b border-gray-100 dark:border-gray-700/60 last:border-0"
            >
              <td
                class="px-5 py-3 whitespace-nowrap text-gray-800 dark:text-gray-100 font-medium"
              >
                {{ key.name }}
              </td>
              <td class="px-5 py-3 whitespace-nowrap">
                <code
                  class="text-xs bg-gray-100 dark:bg-gray-700 px-2 py-0.5 rounded font-mono text-gray-600 dark:text-gray-300"
                >
                  {{ key.key_prefix }}...
                </code>
              </td>
              <td
                class="px-5 py-3 whitespace-nowrap tabular-nums text-gray-600 dark:text-gray-300"
              >
                {{ formatDate(key.created_at) }}
              </td>
              <td
                class="px-5 py-3 whitespace-nowrap tabular-nums text-gray-600 dark:text-gray-300"
              >
                {{ formatDate(key.last_used_at) }}
              </td>
              <td
                class="px-5 py-3 whitespace-nowrap tabular-nums text-gray-600 dark:text-gray-300"
              >
                {{ key.expires_at ? formatDate(key.expires_at) : 'Never' }}
              </td>
              <td class="px-5 py-3 text-right whitespace-nowrap">
                <button
                  :data-testid="`api-key-revoke-${key.id}`"
                  class="btn-xs bg-red-500 hover:bg-red-600 text-white disabled:opacity-50 disabled:cursor-not-allowed"
                  :disabled="isDemo"
                  @click="revokeKey(key.id)"
                >
                  Revoke
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Keys that no longer work: folded away, kept as a record. -->
    <details
      v-if="!loading && inactiveKeys.length"
      data-testid="api-keys-inactive"
      class="mt-6"
    >
      <summary
        data-testid="api-keys-inactive-summary"
        class="cursor-pointer text-sm font-semibold text-gray-600 dark:text-gray-300 mb-3"
      >
        Revoked and expired ({{ inactiveKeys.length }})
      </summary>
      <div
        class="rounded-2xl bg-white dark:bg-gray-800 shadow-sm overflow-x-auto"
      >
        <table class="w-full table-auto">
          <thead>
            <tr
              class="text-xs uppercase text-gray-600 dark:text-gray-300 border-b border-gray-100 dark:border-gray-700/60"
            >
              <th class="px-5 py-3 text-left font-semibold">Name</th>
              <th class="px-5 py-3 text-left font-semibold">Prefix</th>
              <th class="px-5 py-3 text-left font-semibold">Created</th>
              <th class="px-5 py-3 text-left font-semibold">Last used</th>
              <th class="px-5 py-3 text-right font-semibold">Ended</th>
            </tr>
          </thead>
          <tbody class="text-sm">
            <tr
              v-for="key in inactiveKeys"
              :key="key.id"
              :data-testid="`api-key-row-${key.id}`"
              class="border-b border-gray-100 dark:border-gray-700/60 last:border-0"
            >
              <td
                class="px-5 py-3 whitespace-nowrap text-gray-600 dark:text-gray-300 font-medium"
              >
                {{ key.name }}
              </td>
              <td class="px-5 py-3 whitespace-nowrap">
                <code
                  class="text-xs bg-gray-100 dark:bg-gray-700 px-2 py-0.5 rounded font-mono text-gray-600 dark:text-gray-300"
                >
                  {{ key.key_prefix }}...
                </code>
              </td>
              <td
                class="px-5 py-3 whitespace-nowrap tabular-nums text-gray-600 dark:text-gray-300"
              >
                {{ formatDate(key.created_at) }}
              </td>
              <td
                class="px-5 py-3 whitespace-nowrap tabular-nums text-gray-600 dark:text-gray-300"
              >
                {{ formatDate(key.last_used_at) }}
              </td>
              <td
                class="px-5 py-3 text-right whitespace-nowrap tabular-nums text-gray-600 dark:text-gray-300"
              >
                <span
                  v-if="key.revoked_at"
                  :data-testid="`api-key-revoked-${key.id}`"
                >
                  Revoked {{ formatDate(key.revoked_at) }}
                </span>
                <span v-else :data-testid="`api-key-expired-${key.id}`">
                  Expired {{ formatDate(key.expires_at) }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </div>
</template>
