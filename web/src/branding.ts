import { reactive } from "vue";

export const DEFAULT_NAME = "NodusPBX";

/** Оформление портала: название в шапке и логотип. Читается без входа. */
export const brand = reactive({ name: DEFAULT_NAME, hasLogo: false, version: "" as string });

export function logoUrl(): string {
  return `/api/branding/logo?v=${encodeURIComponent(brand.version)}`;
}

function setIcon(href: string, type?: string): void {
  let link = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  if (!link) {
    link = document.createElement("link");
    link.rel = "icon";
    document.head.appendChild(link);
  }
  if (type) link.type = type;
  else link.removeAttribute("type");
  link.href = href;
}

/** Название во вкладке браузера и значок: свой логотип, если загружен, иначе встроенный. */
export function applyBrand(): void {
  document.title = brand.name;
  if (brand.hasLogo) setIcon(logoUrl());
  else setIcon("/favicon.svg", "image/svg+xml");
}

export async function loadBrand(): Promise<void> {
  try {
    const res = await fetch("/api/branding", { credentials: "same-origin" });
    if (res.ok) {
      const d = (await res.json()) as { name: string; has_logo: boolean; version: string | null };
      brand.name = d.name || DEFAULT_NAME;
      brand.hasLogo = d.has_logo;
      brand.version = d.version ?? "";
    }
  } catch {
    /* нет связи: остаются прежнее название и значок */
  }
  applyBrand();
}
