"use strict";

// Keep account changes and asynchronous responses isolated from each other.
function createGroupController(request, render) {
  let accountKey = null;
  let generation = 0;
  let state = { role: null, groups: [], selected: null, members: [], invitation: null, busy: false, error: "" };
  const publish = () => render({ ...state });

  async function run(action) {
    if (!state.role || state.busy) return false;
    const version = generation;
    const active = () => version === generation;
    state.busy = true;
    state.error = "";
    state.invitation = null;
    publish();
    try {
      await action(active);
      return active();
    } catch (error) {
      if (active()) state.error = error.message || "Не удалось выполнить запрос";
      return false;
    } finally {
      if (active()) {
        state.busy = false;
        publish();
      }
    }
  }

  async function loadMembers(active, id) {
    const members = await request(`/api/groups/${id}/members`);
    if (active()) state.members = members;
  }

  async function loadGroups(active, preferred = state.selected) {
    const groups = await request("/api/groups");
    if (!active()) return;
    state.groups = groups;
    state.selected = null;
    state.members = [];
    if (state.role === "teacher") {
      state.selected = groups.some((group) => group.id === preferred) ? preferred : groups[0]?.id ?? null;
      if (state.selected !== null) await loadMembers(active, state.selected);
    }
  }

  return {
    setAccount(account) {
      const role = ["teacher", "student"].includes(account?.role) ? account.role : null;
      const key = role ? `${role}:${account.id}` : null;
      if (key === accountKey) return Promise.resolve(false);
      accountKey = key;
      generation++;
      state = { role, groups: [], selected: null, members: [], invitation: null, busy: false, error: "" };
      publish();
      return role ? run(loadGroups) : Promise.resolve(true);
    },
    refresh: () => run(loadGroups),
    select(id) {
      if (state.role !== "teacher" || !state.groups.some((group) => group.id === id)) return Promise.resolve(false);
      return run(async (active) => {
        state.selected = id;
        state.members = [];
        publish();
        await loadMembers(active, id);
      });
    },
    create(name) {
      if (state.role !== "teacher") return Promise.resolve(false);
      return run(async (active) => {
        const group = await request("/api/groups", { method: "POST", body: JSON.stringify({ name }) });
        if (active()) await loadGroups(active, group.id);
      });
    },
    add(username) {
      if (state.role !== "teacher" || state.selected === null) return Promise.resolve(false);
      const id = state.selected;
      return run(async (active) => {
        await request(`/api/groups/${id}/members`, { method: "POST", body: JSON.stringify({ username }) });
        if (active()) await loadMembers(active, id);
      });
    },
    invite() {
      if (state.role !== "teacher" || state.selected === null) return Promise.resolve(false);
      const id = state.selected;
      return run(async (active) => {
        const result = await request(`/api/groups/${id}/invitations`, { method: "POST" });
        if (active()) state.invitation = result;
      });
    },
    remove(studentId) {
      if (state.role !== "teacher" || state.selected === null) return Promise.resolve(false);
      const id = state.selected;
      return run(async (active) => {
        await request(`/api/groups/${id}/members/${studentId}`, { method: "DELETE" });
        if (active()) await loadMembers(active, id);
      });
    },
  };
}

function mountGroupPanel(find, element, request, onView = () => {}) {
  const panel = find("groups-panel");
  const teacher = find("groups-teacher");
  const select = find("group-select");
  const roster = find("group-roster");
  const createForm = find("group-create-form");
  const memberForm = find("group-member-form");
  const name = find("group-name");
  const username = find("group-member-name");
  let accountKey = null;
  let accountVersion = 0;
  const controller = createGroupController(request, (view) => {
    onView(view);
    panel.classList.toggle("hidden", !view.role);
    teacher.classList.toggle("hidden", view.role !== "teacher");
    find("groups-student").classList.toggle("hidden", view.role !== "student");
    find("groups-status").textContent = view.error || (view.busy ? "Загрузка…" : "");
    find("groups-refresh").disabled = view.busy;
    name.disabled = view.busy;
    find("group-create-button").disabled = view.busy;
    select.disabled = view.busy || !view.groups.length;
    username.disabled = view.busy || view.selected === null;
    find("group-member-button").disabled = username.disabled;
    select.replaceChildren();
    for (const group of view.groups) {
      const option = element("option", "", group.name);
      option.value = String(group.id);
      select.append(option);
    }
    if (!view.groups.length) select.append(element("option", "", "Нет групп"));
    if (view.selected !== null) select.value = String(view.selected);
    const studentList = find("groups-student");
    studentList.replaceChildren();
    if (view.role === "student") {
      if (!view.groups.length && !view.busy && !view.error) studentList.append(element("p", "muted", "Вы пока не состоите в учебных группах."));
      if (view.groups.length) {
        const list = element("ul", "group-list");
        for (const group of view.groups) list.append(element("li", "", group.name));
        studentList.append(list);
      }
    }
    find("group-invite-button").disabled = view.busy || view.role !== "teacher" || view.selected === null;
    find("group-invitation-code").textContent = view.invitation ? view.invitation.invitation : "";
    find("group-invitation-result").classList.toggle("hidden", !view.invitation);
    roster.replaceChildren();
    if (view.role !== "teacher" || view.selected === null) return;
    if (!view.members.length && !view.busy && !view.error) roster.append(element("p", "muted", "В группе пока нет учеников."));
    for (const member of view.members) {
      const row = element("div", "group-member-row");
      row.append(element("span", "", member.username));
      const remove = element("button", "text-button", "Исключить");
      remove.type = "button";
      remove.disabled = view.busy;
      remove.setAttribute("aria-label", `Исключить ${member.username} из группы`);
      remove.addEventListener("click", () => controller.remove(member.id));
      row.append(remove);
      roster.append(row);
    }
  });
  find("group-invite-button").addEventListener("click", () => controller.invite());
  find("groups-refresh").addEventListener("click", () => controller.refresh());
  select.addEventListener("change", () => controller.select(Number(select.value)));
  createForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const version = accountVersion;
    if (await controller.create(name.value.trim()) && version === accountVersion) name.value = "";
  });
  memberForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const version = accountVersion;
    if (await controller.add(username.value.trim()) && version === accountVersion) username.value = "";
  });
  return {
    setAccount(account) {
      const key = account ? `${account.role}:${account.id}` : null;
      if (key !== accountKey) {
        accountKey = key;
        accountVersion++;
        name.value = "";
        username.value = "";
      }
      return controller.setAccount(account);
    },
  };
}

if (typeof module !== "undefined" && module.exports) module.exports = { createGroupController, mountGroupPanel };
