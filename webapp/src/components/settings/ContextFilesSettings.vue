<script setup lang="ts">
// Settings → Context files (W13): the account's lists of names and words
// that prime OCR and transcription. One row per file, one open at a time
// (mockup 261201-per-user-settings-and-demo, pick 1b-B). In a demo account
// the files are read-only: the server answers 403 demo_locked to a write.
import { computed, onMounted, reactive, ref } from 'vue'
import { storeToRefs } from 'pinia'
import BaseModal from '@/components/BaseModal.vue'
import LockLine from '@/components/LockLine.vue'
import { ApiRequestError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import {
  byteLength,
  formatKb,
  isValidFileName,
  useContextFilesStore,
} from '@/stores/contextFiles'

const STARTERS = ['people', 'places', 'glossary'] as const

const authStore = useAuthStore()
const store = useContextFilesStore()
const { files, maxFileBytes, maxAccountBytes, usedBytes, accountFull } =
  storeToRefs(store)

const locked = computed(() => authStore.isDemo)

const BTN_PRIMARY =
  'btn-sm bg-accent-500 hover:bg-accent-600 text-white disabled:opacity-50 disabled:cursor-not-allowed'
const BTN_SECONDARY =
  'btn-sm bg-panel border-control-border text-ink-secondary hover:text-ink disabled:opacity-50 disabled:cursor-not-allowed'

// --- Open row and its draft --------------------------------------------------

const openName = ref<string | null>(null)
// Unsaved text per file, so switching rows keeps an edit.
const drafts = reactive<Record<string, string>>({})
const saving = ref(false)
const savedName = ref<string | null>(null)
const errors = reactive<Record<string, string>>({})

onMounted(async () => {
  await store.load()
  openName.value = files.value[0]?.name ?? null
})

function toggle(name: string): void {
  openName.value = openName.value === name ? null : name
}

function draftOf(name: string): string {
  return drafts[name] ?? files.value.find((f) => f.name === name)?.content ?? ''
}

function onEdit(name: string, text: string): void {
  drafts[name] = text
  savedName.value = null
  delete errors[name]
}

function draftBytes(name: string): number {
  return byteLength(draftOf(name))
}

function isOver(name: string): boolean {
  return draftBytes(name) > maxFileBytes.value
}

function isChanged(name: string): boolean {
  const file = files.value.find((f) => f.name === name)
  return name in drafts && drafts[name] !== file?.content
}

function errorFor(name: string): string | null {
  if (isOver(name)) {
    return `This file is over ${formatKb(maxFileBytes.value)}. Shorten it to save.`
  }
  return errors[name] ?? null
}

function percent(bytes: number, max: number): number {
  return Math.min(100, (bytes / max) * 100)
}

function formatSaved(iso: string): string {
  return new Date(iso).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function messageOf(e: unknown): string {
  if (e instanceof ApiRequestError || e instanceof Error) return e.message
  return 'Could not save the file. Try again.'
}

async function saveFile(name: string): Promise<void> {
  if (locked.value || isOver(name) || !isChanged(name)) return
  saving.value = true
  const sent = draftOf(name)
  try {
    await store.save(name, sent)
    // Keep anything typed while the save was in flight.
    if (drafts[name] === sent) delete drafts[name]
    savedName.value = name
  } catch (e) {
    errors[name] = messageOf(e)
  } finally {
    saving.value = false
  }
}

// --- Add ---------------------------------------------------------------------

const addOpen = ref(false)
const newName = ref('')
const nameError = ref<string | null>(null)
// A starter button's failure: shown on the empty state, not the dialog.
const createError = ref<string | null>(null)
const adding = ref(false)

function openAdd(): void {
  newName.value = ''
  nameError.value = null
  addOpen.value = true
}

async function create(name: string): Promise<boolean> {
  adding.value = true
  createError.value = null
  try {
    await store.save(name, '')
    openName.value = name
    return true
  } catch (e) {
    nameError.value = messageOf(e)
    createError.value = messageOf(e)
    return false
  } finally {
    adding.value = false
  }
}

async function addStarter(name: string): Promise<void> {
  await create(name)
}

async function reload(): Promise<void> {
  await store.load()
  openName.value = files.value[0]?.name ?? null
}

async function confirmAdd(): Promise<void> {
  const name = newName.value.trim()
  if (store.hasFile(name)) {
    nameError.value = `You already have a file called ${name}. Pick another name.`
    return
  }
  if (!isValidFileName(name)) {
    nameError.value =
      'Use letters, digits, spaces, _ or -, starting with a letter or digit, up to 48 characters.'
    return
  }
  if (await create(name)) addOpen.value = false
}

// --- Delete ------------------------------------------------------------------

const deleteName = ref<string | null>(null)
const deleting = ref(false)
const deleteError = ref<string | null>(null)

const deleteOpen = computed({
  get: () => deleteName.value !== null,
  set: (open: boolean) => {
    if (!open) deleteName.value = null
  },
})

function askDelete(name: string): void {
  deleteError.value = null
  deleteName.value = name
}

async function confirmDelete(): Promise<void> {
  const name = deleteName.value
  if (name === null) return
  deleting.value = true
  try {
    await store.remove(name)
    delete drafts[name]
    if (openName.value === name) openName.value = null
    deleteName.value = null
  } catch (e) {
    deleteError.value = messageOf(e)
  } finally {
    deleting.value = false
  }
}
</script>

<template>
  <div data-testid="context-files-settings">
    <div v-if="store.loadError" class="space-y-2">
      <p class="text-sm text-error-ink" data-testid="context-files-load-error">
        Could not load your context files: {{ store.loadError }}
      </p>
      <button
        type="button"
        :class="BTN_SECONDARY"
        :disabled="store.loading"
        data-testid="context-files-retry"
        @click="reload"
      >
        Try again
      </button>
    </div>

    <p
      v-else-if="!store.loaded"
      class="text-sm text-ink-secondary"
      data-testid="context-files-loading"
    >
      Loading…
    </p>

    <template v-else>
      <LockLine v-if="locked" class="mb-3" data-testid="context-files-locked">
        Context files are locked in the demo account. In your own account you
        can add and edit them here.
      </LockLine>

      <!-- No files yet -->
      <div
        v-if="files.length === 0"
        class="p-6 bg-panel border border-line rounded-xl shadow-xs text-sm text-ink-secondary space-y-3"
        data-testid="context-files-empty"
      >
        <h2 class="text-base font-semibold text-ink">No context files yet</h2>
        <p>
          A context file lists the names and words you write about: people,
          places, anything Journal might misread. Journal reads your files
          before each handwritten page or voice note, so it spells those names
          your way.
        </p>
        <button
          type="button"
          :class="BTN_PRIMARY"
          :disabled="locked"
          data-testid="context-files-add"
          @click="openAdd"
        >
          Add a file
        </button>
        <div class="flex flex-wrap items-center gap-2 text-xs">
          <span>Or start with</span>
          <button
            v-for="starter in STARTERS"
            :key="starter"
            type="button"
            :class="BTN_SECONDARY"
            :disabled="locked || adding"
            :data-testid="`context-files-starter-${starter}`"
            @click="addStarter(starter)"
          >
            {{ starter }}
          </button>
        </div>
        <p
          v-if="createError"
          class="text-sm text-error-ink"
          role="alert"
          data-testid="context-files-create-error"
        >
          {{ createError }}
        </p>
        <p class="text-xs">
          Plain text or Markdown, up to {{ formatKb(maxFileBytes) }} a file and
          {{ formatKb(maxAccountBytes) }} in all.
        </p>
      </div>

      <!-- The files -->
      <div
        v-else
        class="bg-panel border border-line rounded-xl shadow-xs"
        data-testid="context-files-card"
      >
        <div class="p-4 sm:p-5 space-y-3">
          <div>
            <h2 class="text-base font-semibold text-ink">Context files</h2>
            <p class="text-sm text-ink-secondary mt-1">
              Lists of the names and words in your journal. Journal reads them
              before it reads a handwritten page or a voice note, so it spells
              those names your way. Changes apply to pages and voice notes you
              add from now on.
            </p>
          </div>
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="min-w-[12rem] flex-1 max-w-xs">
              <div class="h-1.5 rounded-full bg-line overflow-hidden">
                <div
                  class="h-full bg-ink-secondary"
                  :style="{ width: `${percent(usedBytes, maxAccountBytes)}%` }"
                />
              </div>
              <p
                class="text-xs text-ink-secondary mt-1"
                data-testid="context-files-usage"
              >
                {{ formatKb(usedBytes) }} of {{ formatKb(maxAccountBytes) }}
                used
              </p>
            </div>
            <button
              type="button"
              :class="BTN_PRIMARY"
              :disabled="locked || accountFull"
              data-testid="context-files-add"
              @click="openAdd"
            >
              Add a file
            </button>
          </div>
          <p
            v-if="accountFull"
            class="text-xs text-ink-secondary"
            data-testid="context-files-full"
          >
            Your files are at {{ formatKb(maxAccountBytes) }}, the most an
            account holds. Shorten or delete a file to add another.
          </p>
        </div>

        <ul class="border-t border-line divide-y divide-line">
          <li
            v-for="file in files"
            :key="file.name"
            data-testid="context-file-row"
          >
            <button
              type="button"
              class="w-full flex items-center gap-3 px-4 sm:px-5 py-3.5 text-left"
              :aria-expanded="openName === file.name"
              data-testid="context-file-toggle"
              @click="toggle(file.name)"
            >
              <span class="font-mono text-sm font-semibold text-ink">{{
                file.name
              }}</span>
              <span
                class="ml-auto text-xs whitespace-nowrap"
                :class="
                  isOver(file.name) ? 'text-error-ink' : 'text-ink-secondary'
                "
              >
                {{ formatKb(draftBytes(file.name)) }}
              </span>
              <svg
                class="w-3 h-3 shrink-0 fill-current text-ink-secondary transition-transform"
                :class="openName === file.name && 'rotate-180'"
                viewBox="0 0 12 12"
                aria-hidden="true"
              >
                <path d="M6 8.4.8 3.2 2 2l4 4 4-4 1.2 1.2L6 8.4Z" />
              </svg>
            </button>

            <div
              v-if="openName === file.name"
              class="px-4 sm:px-5 pb-4 space-y-3"
            >
              <label class="block">
                <span class="sr-only">Contents of {{ file.name }}</span>
                <textarea
                  class="form-textarea w-full font-mono text-sm"
                  rows="10"
                  spellcheck="false"
                  :readonly="locked"
                  :value="draftOf(file.name)"
                  :aria-invalid="isOver(file.name) || undefined"
                  data-testid="context-file-editor"
                  @input="
                    onEdit(
                      file.name,
                      ($event.target as HTMLTextAreaElement).value,
                    )
                  "
                />
              </label>
              <p
                v-if="errorFor(file.name)"
                class="text-sm text-error-ink"
                role="alert"
                data-testid="context-file-error"
              >
                {{ errorFor(file.name) }}
              </p>
              <div class="flex flex-wrap items-end justify-between gap-3">
                <div class="min-w-[12rem] flex-1 max-w-xs">
                  <div class="h-1.5 rounded-full bg-line overflow-hidden">
                    <div
                      class="h-full"
                      :class="
                        isOver(file.name) ? 'bg-error-ink' : 'bg-ink-secondary'
                      "
                      :style="{
                        width: `${percent(draftBytes(file.name), maxFileBytes)}%`,
                      }"
                    />
                  </div>
                  <p class="text-xs text-ink-secondary mt-1">
                    {{ formatKb(draftBytes(file.name)) }} of
                    {{ formatKb(maxFileBytes) }} · saved
                    {{ formatSaved(file.updated_at) }}
                    <span
                      v-if="savedName === file.name"
                      class="text-success-ink"
                      data-testid="context-file-saved"
                      >· Saved</span
                    >
                  </p>
                </div>
                <div class="flex gap-2">
                  <button
                    type="button"
                    :class="BTN_SECONDARY"
                    :disabled="locked"
                    data-testid="context-file-delete"
                    @click="askDelete(file.name)"
                  >
                    Delete file
                  </button>
                  <button
                    type="button"
                    :class="BTN_PRIMARY"
                    :disabled="
                      locked ||
                      saving ||
                      isOver(file.name) ||
                      !isChanged(file.name)
                    "
                    data-testid="context-file-save"
                    @click="saveFile(file.name)"
                  >
                    {{ saving ? 'Saving…' : 'Save changes' }}
                  </button>
                </div>
              </div>
            </div>
          </li>
        </ul>
      </div>
    </template>

    <BaseModal v-model="addOpen" title="Add a context file" size="sm">
      <form id="context-file-add-form" @submit.prevent="confirmAdd">
        <label for="context-file-name" class="block text-sm text-ink-secondary"
          >Name</label
        >
        <input
          id="context-file-name"
          v-model="newName"
          type="text"
          class="form-input w-full mt-1"
          autocomplete="off"
          :aria-invalid="nameError !== null || undefined"
          data-testid="context-file-name-input"
          @input="nameError = null"
        />
        <p
          v-if="nameError"
          class="text-sm text-error-ink mt-1"
          data-testid="context-file-name-error"
        >
          {{ nameError }}
        </p>
        <p class="text-xs text-ink-secondary mt-1">
          A word or two, like people or family. Journal reads the file under
          this name.
        </p>
      </form>
      <template #footer>
        <button type="button" :class="BTN_SECONDARY" @click="addOpen = false">
          Cancel
        </button>
        <button
          type="submit"
          form="context-file-add-form"
          :class="BTN_PRIMARY"
          :disabled="adding"
          data-testid="context-file-add-confirm"
          @click.prevent="confirmAdd"
        >
          {{ adding ? 'Adding…' : 'Add file' }}
        </button>
      </template>
    </BaseModal>

    <BaseModal
      v-model="deleteOpen"
      :title="`Delete ${deleteName ?? ''}?`"
      size="sm"
    >
      <p>
        Journal stops using these names when it reads new pages and voice notes.
        Entries it has already read keep their text.
      </p>
      <p v-if="deleteError" class="text-sm text-error-ink mt-2">
        {{ deleteError }}
      </p>
      <template #footer>
        <button type="button" :class="BTN_SECONDARY" @click="deleteName = null">
          Cancel
        </button>
        <button
          type="button"
          class="btn-sm bg-red-500 hover:bg-red-600 text-white disabled:opacity-50"
          :disabled="deleting"
          data-testid="context-file-delete-confirm"
          @click="confirmDelete"
        >
          {{ deleting ? 'Deleting…' : 'Delete file' }}
        </button>
      </template>
    </BaseModal>
  </div>
</template>
