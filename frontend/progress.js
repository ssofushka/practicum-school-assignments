"use strict";

function createProgressController(request, render) {
  let generation = 0;
  let state = { teacher: false, groupId: null, available: false, busy: false, error: "", report: null };
  const publish = () => render({ ...state });

  return {
    setContext(view) {
      const teacher = view.role === "teacher";
      const groupId = teacher ? view.selected : null;
      const available = teacher && groupId !== null && !view.busy && !view.error;
      if (teacher === state.teacher && groupId === state.groupId && available === state.available) return;
      generation++;
      state = { teacher, groupId, available, busy: false, error: "", report: null };
      publish();
    },
    async load() {
      if (!state.available || state.busy) return false;
      const version = ++generation;
      const groupId = state.groupId;
      state.busy = true;
      state.error = "";
      state.report = null;
      publish();
      try {
        const report = await request(`/api/groups/${groupId}/progress`);
        if (version !== generation) return false;
        if (report.group.id !== groupId) throw new Error("Получен отчёт другой группы");
        state.report = report;
        return true;
      } catch (error) {
        if (version === generation) state.error = error.message || "Не удалось сформировать отчёт";
        return false;
      } finally {
        if (version === generation) {
          state.busy = false;
          publish();
        }
      }
    },
  };
}

const progressColumns = [
  ["total", "Всего"], ["accepted", "Принято"], ["pending", "На проверке"],
  ["revision", "На доработку"], ["missing", "Не сдано"], ["overdue_missing", "Просрочено без ответа"],
];

function progressTable(element, heading, label, rows, nameFor) {
  const section = element("section", "stack");
  section.append(element("h5", "", heading));
  if (!rows.length) {
    section.append(element("p", "muted", "Нет данных для отчёта."));
    return section;
  }
  const wrap = element("div", "progress-table-wrap");
  const table = element("table", "progress-table");
  const head = element("thead", "");
  const header = element("tr", "");
  for (const title of [label, ...progressColumns.map((column) => column[1])]) {
    const cell = element("th", "", title);
    cell.scope = "col";
    header.append(cell);
  }
  head.append(header);
  table.append(head);
  const body = element("tbody", "");
  for (const row of rows) {
    const tr = element("tr", "");
    const cell = element("th", "", nameFor(row));
    cell.scope = "row";
    tr.append(cell);
    for (const [key] of progressColumns) tr.append(element("td", "", String(row[key])));
    body.append(tr);
  }
  table.append(body);
  wrap.append(table);
  section.append(wrap);
  return section;
}

function mountProgressPanel(find, element, request) {
  const panel = find("group-progress-panel");
  const load = find("group-progress-load");
  const select = find("report-group-select");
  let groupsView = { role: null, groups: [], busy: false, error: "" };
  let selected = null;
  const status = find("group-progress-status");
  const content = find("group-progress-content");
  const download = find("group-progress-export");
  const controller = createProgressController(request, (view) => {
    panel.classList.toggle("hidden", !view.teacher);
    load.disabled = !view.available || view.busy;
    load.textContent = view.report ? "Обновить отчёт" : "Сформировать отчёт";
    status.textContent = view.error || (view.busy ? "Формирование отчёта…" :
      view.available ? "" : "Выберите доступную учебную группу.");
    content.replaceChildren();
    download.classList.add("hidden");
    download.removeAttribute("href");
    if (!view.report) return;
    const report = view.report;
    const summary = element("div", "progress-summary");
    for (const [label, value] of [
      ["Ученики", report.student_count], ["Задания", report.assignment_count],
      ...progressColumns.map(([key, label]) => [label, report.summary[key]]),
    ]) {
      const card = element("div", "progress-metric");
      card.append(element("strong", "", String(value)), element("small", "", label));
      summary.append(card);
    }
    content.append(element("h5", "", report.group.name), summary);
    content.append(element("small", "muted", "Просроченные без ответа входят в число несданных. Отчёт отражает состояние на момент формирования."));
    content.append(progressTable(element, "По ученикам", "Ученик", report.students, (row) => row.username));
    content.append(progressTable(element, "По заданиям", "Задание", report.assignments,
      (row) => `${row.title} · ${row.subject}`));
    download.href = `/api/groups/${view.groupId}/progress.csv`;
    download.classList.remove("hidden");
  });
  load.addEventListener("click", () => controller.load());
  function updateSelection(view) {
    groupsView = view;
    const groups = view.role === "teacher" ? view.groups : [];
    if (!groups.some((group) => group.id === selected)) selected = groups[0]?.id ?? null;
    select.replaceChildren();
    if (!groups.length) select.append(element("option", "", "Нет групп"));
    for (const group of groups) {
      const option = element("option", "", group.name);
      option.value = String(group.id);
      select.append(option);
    }
    if (selected !== null) select.value = String(selected);
    select.disabled = view.busy || !groups.length;
    controller.setContext({ ...view, selected });
  }
  select.addEventListener("change", () => {
    selected = Number(select.value);
    updateSelection(groupsView);
  });
  return { setGroups: updateSelection };
}

if (typeof module !== "undefined" && module.exports) module.exports = { createProgressController, mountProgressPanel };
