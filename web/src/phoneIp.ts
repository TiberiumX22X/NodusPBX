// Адрес телефона из регистрации или реестра → ссылка на его веб-страницу. Порт SIP отбрасывается
// (веб-интерфейс телефона на обычном http), принимаются только настоящие IPv4/IPv6-адреса, чтобы
// в href не попало ничего, кроме адреса.
const V4 = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/;
const V6 = /^[0-9a-fA-F:]+$/;

export function phoneHost(raw: string | null | undefined): string | null {
  if (!raw) return null;
  let s = raw.trim();
  const br = /^\[([0-9a-fA-F:]+)\](?::\d+)?$/.exec(s);
  if (br) return br[1].includes(":") ? br[1] : null;
  if ((s.match(/:/g) ?? []).length === 1) s = s.split(":")[0]; // 192.168.0.5:5060
  const m = V4.exec(s);
  if (m) return m.slice(1).every((p) => Number(p) <= 255) ? s : null;
  return (s.match(/:/g) ?? []).length >= 2 && V6.test(s) ? s : null;
}

export function phoneUrl(raw: string | null | undefined): string | null {
  const h = phoneHost(raw);
  if (!h) return null;
  return h.includes(":") ? `http://[${h}]/` : `http://${h}/`;
}
