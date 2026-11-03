<template>
  <section class="card panel brand-panel" aria-label="Логотип станции">
    <h2>Логотип</h2>
    <div class="muted">
      Название в шапке и во вкладке браузера берётся из поля «Название станции» выше. Логотип показывается в шапке,
      на странице входа и как значок вкладки браузера.
    </div>
    <div class="preview">
      <Brand :size="40" />
    </div>
    <div class="muted small">Картинка PNG, JPEG, WebP, GIF или ICO, не больше 512 КБ; лучше квадратная, от 64×64 точек. SVG не принимается.</div>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="msg" role="status" class="ok-note">{{ msg }}</div>
    <div class="row">
      <input ref="file" title="Выбрать файл логотипа: он сразу загрузится на станцию и заменит прежний" type="file" accept="image/png,image/jpeg,image/webp,image/gif,image/x-icon,.ico" :disabled="busy" aria-label="Файл логотипа" @change="onFile" />
      <button title="Убрать загруженный логотип и вернуть встроенный значок" type="button" class="danger" :disabled="busy || !brand.hasLogo" @click="remove">Убрать логотип</button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { api, upload } from "../api";
import { applyBrand, brand, loadBrand } from "../branding";
import Brand from "./Brand.vue";

const MAX = 512 * 1024;
const file = ref<HTMLInputElement | null>(null);
const busy = ref(false);
const error = ref("");
const msg = ref("");

async function onFile(e: Event) {
  const f = (e.target as HTMLInputElement).files?.[0];
  error.value = "";
  msg.value = "";
  if (!f) return;
  if (f.size > MAX) {
    error.value = "Файл больше 512 КБ: уменьшите картинку";
    if (file.value) file.value.value = "";
    return;
  }
  busy.value = true;
  try {
    await upload("/api/branding/logo", f);
    await loadBrand();
    msg.value = "Логотип загружен";
  } catch (err) {
    error.value = (err as Error).message;
  } finally {
    busy.value = false;
    if (file.value) file.value.value = "";
  }
}

async function remove() {
  if (!window.confirm("Убрать логотип и вернуть встроенный значок?")) return;
  busy.value = true;
  error.value = "";
  msg.value = "";
  try {
    await api("DELETE", "/api/branding/logo");
    await loadBrand();
    applyBrand();
    msg.value = "Логотип убран";
  } catch (err) {
    error.value = (err as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.brand-panel { display: flex; flex-direction: column; gap: 12px; margin-top: 16px; }
.preview { padding: 14px; border: 1px dashed var(--border); border-radius: 8px; background: var(--soft); }
</style>
