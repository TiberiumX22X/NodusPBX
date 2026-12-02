import { mount, flushPromises } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import ModelsView from "./views/ModelsView.vue";

it("применяет безопасные значения пресета Fanvil и объясняет автоответ", async () => {
  HTMLDialogElement.prototype.showModal = vi.fn();
  const ex = {name:"Fanvil J6",vendor:"Fanvil",key_count:18,template_body:"x={{ number }}",content_type:"text/plain",file_name_pattern:"{mac}.cfg",params:{auto_answer:false}};
  vi.stubGlobal("fetch",vi.fn(async (url:string)=>new Response(JSON.stringify(url.includes("/examples")?[ex]:[]), {status:200,headers:{"content-type":"application/json"}})));
  const w = mount(ModelsView);
  await flushPromises();
  await w.findAll("button").find(b=>b.text()==="Добавить модель")!.trigger("click");
  await w.find("select[title='Выберите производителя из готового списка; остальное подставится само']").setValue("Fanvil");
  await w.vm.$nextTick();
  const aa = w.find("input[type=checkbox][title^='Fanvil автоматически']");
  expect((aa.element as HTMLInputElement).checked).toBe(false);
  expect(w.text()).toContain("Автоответ на входящие вызовы");
  expect(w.text()).toContain("Яркость переводится в шкалу 1–16");
});
