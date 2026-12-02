// Сетка клавиш телефона: чистые операции для редактора (без сети и без DOM).
export type KeyMode = "blf" | "line";
export interface Slot { number: string; label: string; mode: KeyMode }
export interface KeyItem { position: number; number: string; label: string | null; mode: KeyMode }
export interface Zone { id: string; title: string; from: number; to: number; module: number }

export const PER_MODULE = 40;
export interface KeyLayout { phone_page_size?: number; module_page_size?: number; module_pages?: number; max_modules?: number }
export const moduleCapacity = (l: KeyLayout = {}) => (l.module_page_size ?? 40) * (l.module_pages ?? 1);

export const emptySlot = (): Slot => ({ number: "", label: "", mode: "blf" });
export const isEmpty = (s: Slot) => !s.number.trim();

/** Зоны: клавиши на самом аппарате, затем панели расширения (EXT) по 40. */
export function zonesOf(own: number, modules: number, layout: KeyLayout = {}): Zone[] {
  if (own <= 0) return [];
  const out: Zone[] = [];
  const phoneSize = layout.phone_page_size || own;
  for (let p = 0; p * phoneSize < own; p++) {
    out.push({ id: p ? `phone${p + 1}` : "phone", title: phoneSize === own ? `На аппарате (клавиши 1–${own})` : `Аппарат · страница ${p + 1}`, from: p * phoneSize + 1, to: Math.min(own, (p + 1) * phoneSize), module: 0 });
  }
  const pages = layout.module_pages ?? 1;
  const size = layout.module_page_size ?? 40;
  for (let m = 1; m <= modules; m++) {
    for (let p = 0; p < pages; p++) {
      const from = own + (m - 1) * moduleCapacity(layout) + p * size + 1;
      out.push({ id: pages === 1 ? `ext${m}` : `ext${m}page${p + 1}`, title: `Панель расширения EXT ${m}${pages > 1 ? ` · страница ${p + 1}` : ""} (клавиши ${from}–${from + size - 1})`, from, to: from + size - 1, module: m });
    }
  }
  return out;
}

export function toSlots(keys: KeyItem[], total: number): Slot[] {
  const slots = Array.from({ length: total }, emptySlot);
  for (const k of keys) {
    if (k.position >= 1 && k.position <= total) slots[k.position - 1] = { number: k.number, label: k.label ?? "", mode: k.mode };
  }
  return slots;
}

export function fromSlots(slots: Slot[]): KeyItem[] {
  const out: KeyItem[] = [];
  slots.forEach((s, i) => {
    if (!isEmpty(s)) out.push({ position: i + 1, number: s.number.trim(), label: s.label.trim() || null, mode: s.mode });
  });
  return out;
}

/** Размер сетки под нужное число клавиш: добавляет пустые или обрезает (обрезать можно только пустые). */
export function resize(slots: Slot[], total: number): Slot[] {
  if (total >= slots.length) return [...slots, ...Array.from({ length: total - slots.length }, emptySlot)];
  return slots.slice(0, total);
}
export const occupiedBeyond = (slots: Slot[], total: number) => slots.slice(total).some((s) => !isEmpty(s));

/** Поменять две клавиши местами (в том числе с пустой — это и есть «переместить»). */
export function swap(slots: Slot[], a: number, b: number): Slot[] {
  const out = slots.map((s) => ({ ...s }));
  if (a === b || a < 0 || b < 0 || a >= out.length || b >= out.length) return out;
  [out[a], out[b]] = [out[b], out[a]];
  return out;
}

/** Вставить пустую клавишу перед i: всё ниже сдвигается на одну. null, если сдвигать некуда. */
export function insertGap(slots: Slot[], i: number): Slot[] | null {
  if (i < 0 || i >= slots.length || !isEmpty(slots[slots.length - 1])) return null;
  const out = slots.map((s) => ({ ...s }));
  out.splice(i, 0, emptySlot());
  out.pop();
  return out;
}

/** Убрать клавишу i и поднять всё ниже на одну. */
export function removeShift(slots: Slot[], i: number): Slot[] {
  const out = slots.map((s) => ({ ...s }));
  if (i < 0 || i >= out.length) return out;
  out.splice(i, 1);
  out.push(emptySlot());
  return out;
}

/** Применить прочитанный файл: replace — вместо всего, иначе поверх по позициям. Что не влезло — в `skipped`. */
export function applyImport(slots: Slot[], keys: KeyItem[], replace: boolean): { slots: Slot[]; skipped: number } {
  const base = replace ? slots.map(emptySlot) : slots.map((s) => ({ ...s }));
  let skipped = 0;
  for (const k of keys) {
    if (k.position < 1 || k.position > base.length) skipped++;
    else base[k.position - 1] = { number: k.number, label: k.label ?? "", mode: k.mode };
  }
  return { slots: base, skipped };
}
