"use strict";

function createAudienceController(request, render) {
  let key = null;
  let version = 0;
  let state = { teacher: false, enabled: false, busy: false, error: "", groups: [], selected: new Set() };
  const publish = () => render({ ...state, selected: new Set(state.selected) });

  async function refresh() {
    if (!state.teacher || !state.enabled || state.busy) return;
    const current = ++version;
    state.busy = true;
    state.error = "";
    publish();
    try {
      const groups = await request("/api/groups");
      if (current !== version) return;
      state.groups = groups;
      state.selected = new Set(groups.filter((group) => state.selected.has(group.id)).map((group) => group.id));
    } catch (error) {
      if (current !== version) return;
      state.groups = [];
      state.selected.clear();
      state.error = error.message || "Не удалось загрузить группы";
    } finally {
      if (current === version) {
        state.busy = false;
        publish();
      }
    }
  }

  function reset() {
    version++;
    state = { teacher: key !== null, enabled: false, busy: false, error: "", groups: [], selected: new Set() };
    publish();
  }

  return {
    setAccount(account) {
      const next = account?.role === "teacher" ? account.id : null;
      if (next === key) return;
      key = next;
      reset();
    },
    reset,
    refresh,
    toggle(enabled) {
      if (!state.teacher) return;
      reset();
      state.enabled = Boolean(enabled);
      publish();
      if (state.enabled) return refresh();
    },
    select(id, checked) {
      if (!state.teacher || !state.enabled || state.busy || !state.groups.some((group) => group.id === id)) return;
      if (checked) state.selected.add(id);
      else state.selected.delete(id);
    },
    payload() {
      if (!state.enabled) return [];
      if (state.busy || state.error) throw new Error("Сначала успешно загрузите учебные группы.");
      if (!state.selected.size) throw new Error("Выберите хотя бы одну учебную группу.");
      if (state.selected.size > 50) throw new Error("Можно выбрать не более 50 групп.");
      return [...state.selected].sort((a, b) => a - b);
    },
  };
}

function mountAudienceForm(find, element, request) {
  const fieldset = find("assignment-audience");
  const mode = find("assignment-group-mode");
  const options = find("assignment-group-options");
  const list = find("assignment-group-list");
  const status = find("assignment-group-status");
  const refresh = find("assignment-group-refresh");
  const controller = createAudienceController(request, (view) => {
    fieldset.classList.toggle("hidden", !view.teacher);
    mode.checked = view.enabled;
    options.classList.toggle("hidden", !view.enabled);
    refresh.disabled = view.busy;
    status.textContent = view.error || (view.busy ? "Загрузка групп…" : view.groups.length ? "" : "Нет учебных групп. Создайте группу в личном кабинете.");
    list.replaceChildren();
    for (const group of view.groups) {
      const label = element("label", "audience-option");
      const input = element("input", "");
      input.type = "checkbox";
      input.checked = view.selected.has(group.id);
      input.disabled = view.busy;
      input.addEventListener("change", () => controller.select(group.id, input.checked));
      label.append(input, element("span", "", group.name));
      list.append(label);
    }
  });
  mode.addEventListener("change", () => controller.toggle(mode.checked));
  refresh.addEventListener("click", () => controller.refresh());
  return controller;
}

if (typeof module !== "undefined" && module.exports) module.exports = { createAudienceController };
