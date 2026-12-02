// Keep navigation separate so restart behavior can be tested without leaving the page.
export function portalUrl(enableHttps: boolean, href = window.location.href, port?: number): string {
  const url = new URL(href);
  url.protocol = enableHttps ? "https:" : "http:";
  if (port !== undefined) url.port = String(port);
  return url.href;
}

export const portalNavigation = {
  open(url: string) { window.location.assign(url); },
};
