// На телефоне таблицы показываются карточками: каждой ячейке подписывается название её столбца
// (CSS берёт подпись из data-label). Подписи расставляются сами для всех таблиц портала.
export function labelTable(table: HTMLTableElement): void {
  const heads = Array.from(table.querySelectorAll<HTMLTableCellElement>("thead th")).map(
    (h) => (h.textContent ?? "").trim());
  if (!heads.length) return;
  table.querySelectorAll<HTMLTableRowElement>("tbody tr").forEach((tr) => {
    let col = 0;
    Array.from(tr.children).forEach((cell) => {
      const td = cell as HTMLTableCellElement;
      const label = heads[col] ?? "";
      if (label && td.getAttribute("data-label") !== label) td.setAttribute("data-label", label);
      col += td.colSpan || 1;
    });
  });
}

export function labelAll(root: ParentNode = document): void {
  root.querySelectorAll<HTMLTableElement>("table").forEach(labelTable);
}

export function startTableCards(): void {
  if (typeof MutationObserver === "undefined") return;
  let queued = false;
  const run = () => {
    queued = false;
    labelAll();
  };
  new MutationObserver(() => {
    if (!queued) {
      queued = true;
      requestAnimationFrame(run);
    }
  }).observe(document.body, { childList: true, subtree: true });
  labelAll();
}
