import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import JobProgress from "./components/JobProgress.vue";

describe("JobProgress", () => {
  it("показывает проценты, этап и ширину полосы", () => {
    const w = mount(JobProgress, { props: { title: "Обновление…", progress: { percent: 60, stage: "Миграции" } } });
    expect(w.text()).toContain("60%");
    expect(w.text()).toContain("Миграции");
    expect(w.find("[role=progressbar]").attributes("aria-valuenow")).toBe("60");
    expect(w.find(".bar").attributes("style")).toContain("width: 60%");
  });
  it("без данных о ходе показывает «Подготовка», а при перезапуске портала поясняет", () => {
    const w = mount(JobProgress, { props: { title: "Откат…", progress: null, offline: true } });
    expect(w.text()).toContain("Подготовка");
    expect(w.text()).toContain("перезапускается");
    expect(w.find(".bar").attributes("style")).toContain("width: 0%");
  });
});
