<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useJobsStore } from '@/stores/jobs'
import { useDashboardStore } from '@/stores/dashboard'
import { useSettingsStore } from '@/stores/settings'
import { triggerEntityExtraction } from '@/api/entities'
import BatchJobModal from '@/components/BatchJobModal.vue'
import NotificationsSettings from '@/components/NotificationsSettings.vue'
import FitnessConnectionsPanel from '@/components/settings/FitnessConnectionsPanel.vue'
import FitnessSyncPanels from '@/components/settings/FitnessSyncPanels.vue'
import AppearanceSettings from '@/components/settings/AppearanceSettings.vue'
import ContextFilesSettings from '@/components/settings/ContextFilesSettings.vue'
import PronounsField from '@/components/settings/PronounsField.vue'
import LockIcon from '@/components/LockIcon.vue'
import LockLine from '@/components/LockLine.vue'

const authStore = useAuthStore()
const jobsStore = useJobsStore()
const dashboardStore = useDashboardStore()
const settingsStore = useSettingsStore()
const route = useRoute()

const isDemo = computed(() => authStore.isDemo)

// Settings store is loaded lazily — we only need it to know whether mood
// scoring is enabled, which gates the mood-backfill button.
settingsStore.load()

const moodScoringEnabled = computed(
  () => settingsStore.settings?.features.mood_scoring ?? false,
)

// --- Tabs ------------------------------------------------------------------
//
// Tab selection is hash-driven so `/settings#fitness` lands on the Fitness
// tab (e.g. from the FitnessAuthBanner Reconnect button). Mirrors the
// pattern used by `/admin` for tabbed navigation, but here we keep a single
// route and switch sections in-place — these settings panels are cheap to
// keep mounted, so we use v-show rather than v-if to avoid remounting
// on every tab switch.

type TabId =
  | 'profile'
  | 'context'
  | 'notifications'
  | 'fitness'
  | 'maintenance'
  | 'appearance'

// In a demo account the shared login may not change notifications or
// fitness connections, or run jobs (server: demo_policy.py). Those tabs stay,
// marked with a lock, and their controls show disabled (mockup pick 5b-B).
const tabs: { id: TabId; label: string; demoLocked?: boolean }[] = [
  { id: 'profile', label: 'Profile' },
  { id: 'context', label: 'Context files' },
  { id: 'notifications', label: 'Notifications', demoLocked: true },
  { id: 'fitness', label: 'Fitness', demoLocked: true },
  { id: 'maintenance', label: 'Maintenance', demoLocked: true },
  { id: 'appearance', label: 'Appearance' },
]

function tabFromHash(hash: string): TabId {
  const stripped = hash.replace(/^#/, '') as TabId
  return tabs.some((t) => t.id === stripped) ? stripped : 'profile'
}

const activeTab = ref<TabId>(tabFromHash(route.hash))

watch(
  () => route.hash,
  (newHash) => {
    activeTab.value = tabFromHash(newHash)
  },
)

function selectTab(id: TabId) {
  activeTab.value = id
  // Reflect in the URL so deep-links keep working; replaceState avoids
  // polluting browser history with every tab click.
  if (typeof window !== 'undefined') {
    history.replaceState(history.state, '', `#${id}`)
  }
}

// --- Profile: display name editing ------------------------------------------

const editingName = ref(false)
const nameInput = ref('')
const nameSaving = ref(false)
const nameError = ref<string | null>(null)
const showReextractPrompt = ref(false)
const reextractSubmitting = ref(false)

function startEditingName() {
  nameInput.value = authStore.displayName
  nameError.value = null
  editingName.value = true
}

function cancelEditingName() {
  editingName.value = false
  nameError.value = null
}

async function saveDisplayName() {
  const trimmed = nameInput.value.trim()
  if (!trimmed) {
    nameError.value = 'Name cannot be empty'
    return
  }
  if (trimmed === authStore.displayName) {
    editingName.value = false
    return
  }
  nameSaving.value = true
  nameError.value = null
  try {
    await authStore.updateDisplayName(trimmed)
    editingName.value = false
    showReextractPrompt.value = true
  } catch {
    nameError.value = 'Failed to update name'
  } finally {
    nameSaving.value = false
  }
}

async function triggerReextraction() {
  reextractSubmitting.value = true
  try {
    const resp = await triggerEntityExtraction({ stale_only: false })
    jobsStore.trackJob(resp.job_id, 'entity_extraction', {})
    showReextractPrompt.value = false
  } catch {
    // Prompt stays open so user can retry
  } finally {
    reextractSubmitting.value = false
  }
}

function dismissReextractPrompt() {
  showReextractPrompt.value = false
}

// --- Maintenance: per-user batch jobs ---------------------------------------

const showMoodBackfillModal = ref(false)
const showEntityExtractionModal = ref(false)

async function onMoodJobSucceeded(): Promise<void> {
  await dashboardStore.loadMoodTrends()
}
</script>

<template>
  <main class="px-4 sm:px-6 lg:px-8 py-8 w-full max-w-5xl mx-auto">
    <h1
      class="text-2xl font-bold text-gray-900 dark:text-gray-100 mb-6"
      data-testid="settings-heading"
    >
      Settings
    </h1>

    <!-- Tab strip — mirrors the /admin pattern. -->
    <div
      class="border-b border-gray-200 dark:border-gray-700/60 mb-6 overflow-x-auto no-scrollbar"
    >
      <nav
        class="-mb-px flex space-x-6"
        aria-label="Settings tabs"
        data-testid="settings-tabs"
      >
        <button
          v-for="tab in tabs"
          :key="tab.id"
          type="button"
          class="whitespace-nowrap border-b-2 py-3 px-1 text-sm font-medium transition"
          :class="
            activeTab === tab.id
              ? 'border-accent-fg text-accent-600 dark:text-accent-400'
              : 'border-transparent text-gray-600 dark:text-gray-300 hover:text-gray-700 dark:hover:text-gray-300 hover:border-gray-300 dark:hover:border-gray-600'
          "
          :data-testid="`settings-tab-${tab.id}`"
          :aria-current="activeTab === tab.id ? 'page' : undefined"
          @click="selectTab(tab.id)"
        >
          <span class="inline-flex items-center gap-1.5">
            {{ tab.label }}
            <LockIcon v-if="isDemo && tab.demoLocked" />
            <span v-if="isDemo && tab.demoLocked" class="sr-only"
              >(locked in the demo account)</span
            >
          </span>
        </button>
      </nav>
    </div>

    <!-- Profile -->
    <section v-show="activeTab === 'profile'" data-testid="profile-section">
      <div
        class="p-4 bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700/60 rounded-xl shadow-xs"
      >
        <dl
          class="grid grid-cols-1 sm:grid-cols-[10rem_1fr] gap-x-6 gap-y-3 text-sm"
        >
          <dt class="text-gray-600 dark:text-gray-300">Email</dt>
          <dd
            class="font-medium text-gray-900 dark:text-gray-100"
            data-testid="profile-email"
          >
            {{ authStore.user?.email ?? '—' }}
          </dd>

          <dt class="text-gray-600 dark:text-gray-300">Display Name</dt>
          <dd
            class="font-medium text-gray-900 dark:text-gray-100"
            data-testid="profile-display-name"
          >
            <template v-if="!editingName">
              <span data-testid="display-name-value">{{
                authStore.displayName
              }}</span>
              <button
                class="ml-2 text-xs text-accent-fg hover:text-accent-600 dark:hover:text-accent-400 disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:text-accent-fg"
                data-testid="display-name-edit-btn"
                :disabled="isDemo"
                @click="startEditingName"
              >
                Edit
              </button>
              <p class="text-xs text-ink-secondary font-normal mt-1">
                Your full name. Journal uses it to tell which person in your
                entries is you, and to name you in storyline chapters.
              </p>
            </template>
            <template v-else>
              <div class="flex items-center gap-2 mt-1">
                <input
                  v-model="nameInput"
                  type="text"
                  class="form-input text-sm py-1 px-2 w-64"
                  data-testid="display-name-input"
                  @keyup.enter="saveDisplayName"
                  @keyup.escape="cancelEditingName"
                />
                <button
                  class="text-xs text-emerald-600 hover:text-emerald-700 dark:text-emerald-400 dark:hover:text-emerald-300 disabled:opacity-50"
                  data-testid="display-name-save-btn"
                  :disabled="nameSaving"
                  @click="saveDisplayName"
                >
                  {{ nameSaving ? 'Saving...' : 'Save' }}
                </button>
                <button
                  class="text-xs text-gray-500 hover:text-gray-700 dark:hover:text-gray-300"
                  data-testid="display-name-cancel-btn"
                  @click="cancelEditingName"
                >
                  Cancel
                </button>
              </div>
              <p
                v-if="nameError"
                class="text-xs text-error-ink mt-1"
                data-testid="display-name-error"
              >
                {{ nameError }}
              </p>
            </template>
          </dd>

          <dt class="text-gray-600 dark:text-gray-300">Pronouns</dt>
          <dd class="font-medium text-gray-900 dark:text-gray-100">
            <PronounsField />
          </dd>
        </dl>

        <LockLine v-if="isDemo" class="mt-4" data-testid="profile-locked">
          Locked in the demo account. In your own account you can change these.
        </LockLine>

        <!-- Re-extract prompt -->
        <div
          v-if="showReextractPrompt"
          class="mt-4 p-4 bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-700/60 rounded-xl"
          data-testid="reextract-prompt"
        >
          <p class="text-sm text-amber-800 dark:text-amber-200 mb-3">
            Display name changed. Re-run entity extraction on all entries so
            first-person pronouns resolve to the updated name?
          </p>
          <div class="flex gap-2">
            <button
              class="btn text-xs bg-amber-600 hover:bg-amber-700 text-white disabled:opacity-50"
              data-testid="reextract-confirm-btn"
              :disabled="reextractSubmitting"
              @click="triggerReextraction"
            >
              {{ reextractSubmitting ? 'Submitting...' : 'Re-run extraction' }}
            </button>
            <button
              class="btn text-xs bg-gray-200 dark:bg-gray-700 text-gray-700 dark:text-gray-300 hover:bg-gray-300 dark:hover:bg-gray-600"
              data-testid="reextract-dismiss-btn"
              @click="dismissReextractPrompt"
            >
              Skip
            </button>
          </div>
        </div>
      </div>
    </section>

    <!-- Context files -->
    <section v-show="activeTab === 'context'" data-testid="context-section">
      <ContextFilesSettings />
    </section>

    <!-- Notifications -->
    <section
      v-show="activeTab === 'notifications'"
      data-testid="notifications-section"
    >
      <LockLine
        v-if="isDemo"
        size="md"
        class="mb-4"
        data-testid="notifications-locked"
      >
        Notifications are locked in the demo account. In your own account, send
        Journal's notices to your phone here.
      </LockLine>
      <fieldset
        :disabled="isDemo"
        :class="isDemo && 'opacity-50'"
        data-testid="demo-locked-controls"
      >
        <NotificationsSettings />
      </fieldset>
    </section>

    <!-- Fitness -->
    <section v-show="activeTab === 'fitness'" data-testid="fitness-section">
      <LockLine
        v-if="isDemo"
        size="md"
        class="mb-4"
        data-testid="fitness-locked"
      >
        Fitness connections are locked in the demo account. In your own account,
        connect Garmin or Strava here.
      </LockLine>
      <fieldset
        :disabled="isDemo"
        class="space-y-6 min-w-0"
        :class="isDemo && 'opacity-50'"
        data-testid="demo-locked-controls"
      >
        <FitnessConnectionsPanel />
        <FitnessSyncPanels />
      </fieldset>
    </section>

    <!-- Appearance -->
    <section
      v-show="activeTab === 'appearance'"
      data-testid="appearance-section"
    >
      <AppearanceSettings />
    </section>

    <!-- Maintenance -->
    <section
      v-show="activeTab === 'maintenance'"
      data-testid="maintenance-section"
    >
      <p class="text-xs text-gray-600 dark:text-gray-300 mb-3">
        These jobs operate only on your own entries.
      </p>
      <LockLine v-if="isDemo" class="mb-4" data-testid="jobs-locked">
        Jobs are locked in the demo account. In your own account you can score
        moods and extract entities here.
      </LockLine>
      <div class="space-y-4">
        <div
          class="p-4 bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700/60 rounded-xl shadow-xs"
          data-testid="job-mood-backfill"
        >
          <div class="flex items-center justify-between">
            <div class="flex-1 min-w-0 mr-4">
              <p class="text-sm font-medium text-gray-700 dark:text-gray-300">
                Mood Backfill
              </p>
              <p class="text-xs text-gray-600 dark:text-gray-300">
                Score your entries for mood dimensions. Run on new entries or
                re-score existing ones.
              </p>
            </div>
            <button
              type="button"
              class="btn-sm bg-accent-500 hover:bg-accent-600 text-white disabled:opacity-50 disabled:cursor-not-allowed"
              :disabled="isDemo || !moodScoringEnabled"
              :title="
                moodScoringEnabled
                  ? 'Run mood backfill'
                  : 'Mood scoring is disabled'
              "
              data-testid="run-mood-backfill-button"
              @click="showMoodBackfillModal = true"
            >
              Run
            </button>
          </div>
        </div>

        <div
          class="p-4 bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700/60 rounded-xl shadow-xs"
          data-testid="job-entity-extraction"
        >
          <div class="flex items-center justify-between">
            <div class="flex-1 min-w-0 mr-4">
              <p class="text-sm font-medium text-gray-700 dark:text-gray-300">
                Entity Extraction
              </p>
              <p class="text-xs text-gray-600 dark:text-gray-300">
                Extract people, places, and other entities from your entries.
              </p>
            </div>
            <button
              type="button"
              class="btn-sm bg-accent-500 hover:bg-accent-600 text-white disabled:opacity-50 disabled:cursor-not-allowed"
              :disabled="isDemo"
              data-testid="run-entity-extraction-button"
              @click="showEntityExtractionModal = true"
            >
              Run
            </button>
          </div>
        </div>
      </div>
    </section>

    <BatchJobModal
      v-model="showMoodBackfillModal"
      title="Run mood backfill"
      job-kind="mood_backfill"
      @job-succeeded="onMoodJobSucceeded"
    />
    <BatchJobModal
      v-model="showEntityExtractionModal"
      title="Run entity extraction"
      job-kind="entity_extraction"
    />
  </main>
</template>
