<script setup lang="ts">
import { ref } from 'vue'
import AppSidebar from '@/components/layout/AppSidebar.vue'
import AppHeader from '@/components/layout/AppHeader.vue'
import AppToast from '@/components/AppToast.vue'
import FitnessAuthBanner from '@/components/FitnessAuthBanner.vue'
import DemoBanner from '@/components/layout/DemoBanner.vue'

const sidebarOpen = ref(false)
</script>

<template>
  <div
    class="flex flex-col h-[100dvh] overflow-hidden pb-[env(safe-area-inset-bottom)]"
  >
    <DemoBanner />
    <div class="flex flex-1 min-h-0">
      <AppSidebar
        :sidebar-open="sidebarOpen"
        @close-sidebar="sidebarOpen = false"
      />

      <div
        class="relative flex flex-col flex-1 overflow-y-auto overflow-x-hidden"
      >
        <AppHeader
          :sidebar-open="sidebarOpen"
          @toggle-sidebar="sidebarOpen = !sidebarOpen"
        />

        <FitnessAuthBanner />

        <main class="grow">
          <div class="px-4 sm:px-6 lg:px-8 py-8 w-full max-w-[96rem] mx-auto">
            <slot />
          </div>
        </main>
      </div>
    </div>
  </div>

  <AppToast />
</template>
