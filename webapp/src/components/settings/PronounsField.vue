<script setup lang="ts">
// Profile → Pronouns (W13, mockup pick 4A): the pronouns the storyline
// narrator writes about the author with. Saved on pick, like the accent.
// Stored as the `author_pronouns` preference; unset means "they". Locked in
// a demo account (the server answers 403 demo_locked).
import { computed, onMounted, ref } from 'vue'
import { fetchPreferences, updatePreferences } from '@/api/preferences'
import { useAuthStore } from '@/stores/auth'

type Pronouns = 'she' | 'he' | 'they'
const CHOICES: Pronouns[] = ['she', 'he', 'they']
const SUBJECT: Record<Pronouns, string> = { she: 'She', he: 'He', they: 'They' }

const authStore = useAuthStore()
const locked = computed(() => authStore.isDemo)

const saved = ref<Pronouns>('they')
const picked = ref<Pronouns>('they')
const justSaved = ref(false)
const error = ref<string | null>(null)
// Picks can overlap (arrow keys fire a change per press): only the latest
// pick's answer counts, and the first load never undoes a pick.
let latestPick = 0

function asPronouns(value: unknown): Pronouns {
  return CHOICES.includes(value as Pronouns) ? (value as Pronouns) : 'they'
}

onMounted(async () => {
  try {
    const { preferences } = await fetchPreferences()
    if (latestPick > 0) return
    saved.value = asPronouns(preferences.author_pronouns)
    picked.value = saved.value
  } catch {
    // Keep the default; a pick still saves.
  }
})

const firstName = computed(
  () => authStore.displayName.trim().split(/\s+/)[0] || 'You',
)

const sample = computed(
  () =>
    `${firstName.value} walked home the long way, by the river. ` +
    `${SUBJECT[picked.value]} stopped at the bridge and watched the light go.`,
)

async function pick(value: Pronouns): Promise<void> {
  const mine = ++latestPick
  picked.value = value
  justSaved.value = false
  error.value = null
  try {
    await updatePreferences({ author_pronouns: value })
    if (mine !== latestPick) return
    saved.value = value
    justSaved.value = true
  } catch {
    if (mine !== latestPick) return
    picked.value = saved.value
    error.value = 'Could not save your pronouns. Try again.'
  }
}
</script>

<template>
  <div data-testid="pronouns-field">
    <fieldset class="flex flex-wrap items-center gap-x-5 gap-y-2">
      <legend class="sr-only">Pronouns</legend>
      <label
        v-for="choice in CHOICES"
        :key="choice"
        class="inline-flex items-center gap-2 text-sm text-ink"
        :class="locked ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'"
      >
        <input
          type="radio"
          class="form-radio"
          name="author-pronouns"
          :value="choice"
          :checked="picked === choice"
          :disabled="locked"
          :data-testid="`pronouns-${choice}`"
          @change="pick(choice)"
        />
        {{ choice }}
      </label>
      <span
        v-if="justSaved"
        class="text-xs text-success-ink"
        role="status"
        data-testid="pronouns-saved"
        >Saved</span
      >
    </fieldset>
    <p
      v-if="error"
      class="text-xs text-error-ink mt-1"
      role="alert"
      data-testid="pronouns-error"
    >
      {{ error }}
    </p>
    <p class="text-xs text-ink-secondary mt-1 font-normal">
      Storyline chapters are written about you by name, with these pronouns.
      Chapters written from now on use them. Chapters already written keep their
      wording.
    </p>
    <p
      class="mt-2 px-3 py-2 rounded-lg bg-tile text-sm text-ink font-normal"
      data-testid="pronouns-sample"
    >
      <span class="block text-xs text-ink-secondary"
        >A chapter reads like this</span
      >
      {{ sample }}
    </p>
  </div>
</template>
