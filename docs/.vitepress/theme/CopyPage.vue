<script setup lang="ts">
// Copy icon beside the page title: copies the page's Markdown source.
import { useData, withBase } from "vitepress";
import { computed, ref } from "vue";

const { page } = useData();
const href = computed(() => withBase(`/${page.value.relativePath}`));
const copied = ref(false);

async function copy() {
  try {
    const response = await fetch(href.value);
    if (!response.ok) throw new Error(`${response.status}`);
    await navigator.clipboard.writeText(await response.text());
  } catch {
    // no clipboard access (e.g. plain http on another machine): show the Markdown instead
    location.assign(href.value);
    return;
  }
  copied.value = true;
  setTimeout(() => (copied.value = false), 2000);
}
</script>

<template>
  <button
    v-if="!page.isNotFound"
    type="button"
    class="copy-page"
    :class="{ copied }"
    title="Copy page as Markdown"
    aria-label="Copy page as Markdown"
    @click="copy"
  >
    <svg v-if="!copied" viewBox="0 0 24 24" aria-hidden="true">
      <rect x="9" y="9" width="12" height="12" rx="2" />
      <path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1" />
    </svg>
    <svg v-else viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12.5 9.5 18 20 6.5" /></svg>
    <span class="visually-hidden" aria-live="polite">{{ copied ? "Copied" : "" }}</span>
  </button>
</template>
