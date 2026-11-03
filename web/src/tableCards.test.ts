import { describe, expect, it } from "vitest";
import { labelTable } from "./tableCards";

describe("подписи ячеек для карточек на телефоне", () => {
  it("подписывает ячейки названием столбца и учитывает colspan", () => {
    document.body.innerHTML = `<table><thead><tr><th>Номер</th><th>Имя</th><th>Действия</th></tr></thead>
      <tbody><tr><td>7000</td><td>Иванов</td><td>x</td></tr><tr><td colspan="3">Пусто</td></tr></tbody></table>`;
    labelTable(document.querySelector("table")!);
    const tds = document.querySelectorAll("td");
    expect(tds[0].getAttribute("data-label")).toBe("Номер");
    expect(tds[1].getAttribute("data-label")).toBe("Имя");
    expect(tds[2].getAttribute("data-label")).toBe("Действия");
    expect(tds[3].getAttribute("data-label")).toBe("Номер");
  });
});
