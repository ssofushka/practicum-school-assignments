"use strict";

const find = (id) => document.getElementById(id);
const state = { assignments: [], selectedAssignment: null, teacherOpen: false, search: "", subject: "", account: null, registrationEnabled: true, invitationRequired: false, anonymousSubmissionsEnabled: true, legacyTeacherKeyEnabled: false, teacherResultsVersion: 0, assignmentsVersion: 0, accountVersion: 0, accountKey: undefined, accountReady: false };

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const result = response.status === 204 ? null : await response.json();
  if (!response.ok) {
    const detail = Array.isArray(result.detail)
      ? result.detail.map((problem) => problem.msg).join("; ")
      : result.detail || "Не удалось выполнить запрос";
    const error = new Error(detail);
    error.status = response.status;
    throw error;
  }
  return result;
}

let toastTimer;
function notify(message, error = false) {
  const toast = find("toast");
  toast.textContent = message;
  toast.classList.toggle("error", error);
  toast.classList.remove("hidden");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => toast.classList.add("hidden"), 4800);
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function deadlineLabel(dueAt) {
  if (!dueAt) return null;
  const date = new Date(dueAt);
  if (Number.isNaN(date.getTime())) return "Срок сдачи не указан";
  const formatted = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" }).format(date);
  return `${Date.now() > date.getTime() ? "Срок истёк" : "Сдать до"}: ${formatted}`;
}

function renderAssignments() {
  const reviewSelect = find("review-assignment");
  const selectedReview = reviewSelect.value;
  reviewSelect.replaceChildren(element("option", "", "Выберите задание"));
  reviewSelect.firstChild.value = "";
  for (const assignment of state.assignments) {
    const option = element("option", "", assignment.title + " · " + assignment.subject);
    option.value = String(assignment.id);
    reviewSelect.append(option);
  }
  if (state.assignments.some((assignment) => String(assignment.id) === selectedReview)) reviewSelect.value = selectedReview;
  const container = find("assignment-list");
  container.replaceChildren();
  const query = state.search.trim().toLocaleLowerCase("ru");
  const visible = state.assignments.filter((assignment) =>
    (!state.subject || assignment.subject === state.subject)
    && (!query || `${assignment.title} ${assignment.description}`.toLocaleLowerCase("ru").includes(query))
  );
  find("task-counter").textContent = visible.length === state.assignments.length
    ? `${visible.length} заданий`
    : `${visible.length} из ${state.assignments.length}`;

  if (!visible.length) {
    const message = state.assignments.length
      ? "По этому запросу заданий нет. Попробуйте изменить поиск или предмет."
      : "Пока нет заданий. Преподаватель скоро их добавит!";
    container.append(element("div", "empty-card", message));
    return;
  }

  for (const assignment of visible) {
    const card = element("article", "assignment-card");
    card.append(element("span", "subject-pill", assignment.subject));
    card.append(element("h3", "", assignment.title));
    card.append(element("p", "", assignment.description));
    const deadline = deadlineLabel(assignment.due_at);
    if (deadline) card.append(element("p", "muted", deadline));

    const actions = element("div", "card-actions");
    const reply = element("button", "small-link", "Выполнить →");
    reply.type = "button";
    reply.addEventListener("click", () => showAnswer(assignment));
    if (!assignment.archived && state.account?.role !== "teacher") {
      reply.textContent = !state.anonymousSubmissionsEnabled && !state.account ? "Войти, чтобы выполнить →" : "Выполнить →";
      actions.append(reply);
    }
    if (assignment.archived) card.append(element("span", "subject-pill", "В архиве"));

    if (state.teacherOpen) {
      const submissions = element("button", "small-link alt", "Ответы учеников");
      submissions.type = "button";
      submissions.addEventListener("click", () => showSubmissions(assignment));
      actions.append(submissions);
      const archive = element("button", "small-link alt", assignment.archived ? "Восстановить" : "В архив");
      archive.type = "button";
      archive.addEventListener("click", () => changeArchive(assignment));
      actions.append(archive);
    }

    card.append(actions);
    container.append(card);
  }
}

async function reloadAssignments() {
  const includeArchived = state.teacherOpen && find("archive-filter").checked;
  const version = ++state.assignmentsVersion;
  const items = await request(includeArchived ? "/api/assignments?include_archived=true" : "/api/assignments",
    includeArchived ? { headers: { "X-Teacher-Key": find("teacher-key").value } } : {});
  if (version !== state.assignmentsVersion) return;
  state.assignments = items;
  const select = find("subject-filter");
  const subjects = [...new Set(state.assignments.map((assignment) => assignment.subject))].sort((a, b) => a.localeCompare(b, "ru"));
  select.replaceChildren(element("option", "", "Все предметы"));
  select.firstChild.value = "";
  for (const subject of subjects) {
    const option = element("option", "", subject);
    option.value = subject;
    select.append(option);
  }
  if (!subjects.includes(state.subject)) state.subject = "";
  select.value = state.subject;
  renderAssignments();
}

async function changeArchive(assignment) {
  try {
    await request(`/api/assignments/${assignment.id}/archive`, {
      method: "PATCH",
      headers: { "X-Teacher-Key": find("teacher-key").value },
      body: JSON.stringify({ archived: !assignment.archived }),
    });
    await reloadAssignments();
    notify(assignment.archived ? "Задание восстановлено" : "Задание перемещено в архив");
  } catch (error) { notify(error.message, true); }
}

find("archive-filter").addEventListener("change", () => {
  reloadAssignments().catch((error) => notify(error.message, true));
});

find("task-search").addEventListener("input", (event) => {
  state.search = event.target.value;
  renderAssignments();
});

find("subject-filter").addEventListener("change", (event) => {
  state.subject = event.target.value;
  renderAssignments();
});

function showAnswer(assignment) {
  if (state.account?.role === "teacher") return;
  if (!state.anonymousSubmissionsEnabled && !state.account) {
    openAccountPanelForLogin();
    notify("Чтобы отправить решение, войдите в учётную запись ученика.");
    return;
  }
  state.selectedAssignment = assignment;
  find("selected-task").textContent = `${assignment.subject} · ${assignment.title}`;
  find("answer-panel").classList.remove("hidden");
  find("answer-panel").scrollIntoView({ behavior: "smooth", block: "start" });
}

async function showSubmissions(assignment) {
  find("review-panel").classList.remove("hidden");
  find("review-assignment").value = String(assignment.id);
  find("review-panel").scrollIntoView({ behavior: "smooth" });
  const area = find("teacher-results");
  const version = ++state.teacherResultsVersion;
  area.replaceChildren(element("h3", "", `Ответы: ${assignment.title}`), element("p", "muted", "Загружаем..."));
  try {
    const submissions = await request(`/api/assignments/${assignment.id}/submissions`, {
      headers: { "X-Teacher-Key": find("teacher-key").value },
    });
    if (version !== state.teacherResultsVersion || !state.teacherOpen) return;
    area.replaceChildren(element("h3", "", `Ответы: ${assignment.title}`));
    if (!submissions.length) area.append(element("p", "muted", "Пока никто не отправил решение."));
    for (const submission of submissions) {
      const item = element("div", "submission-item");
      item.append(element("strong", "", submission.student_name));
      item.append(element("span", "", submission.submitted_at + " UTC"));
      item.append(element("p", "", submission.answer));
      const form = element("form", "stack");
      const statusLabel = element("label", "", "Статус проверки");
      const statusSelect = element("select");
      for (const [value, label] of [["pending", "Не проверено"], ["accepted", "Принято"], ["revision", "На доработку"]]) {
        const option = element("option", "", label);
        option.value = value;
        statusSelect.append(option);
      }
      statusSelect.value = submission.review_status || "pending";
      const commentLabel = element("label", "", "Комментарий преподавателя");
      const comment = element("textarea");
      comment.maxLength = 2000;
      comment.rows = 3;
      comment.value = submission.teacher_comment || "";
      const save = element("button", "small-link", "Сохранить проверку");
      save.type = "submit";
      statusLabel.append(statusSelect);
      commentLabel.append(comment);
      form.append(statusLabel, commentLabel, save);
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        save.disabled = true;
        try {
          await request(`/api/assignments/${assignment.id}/submissions/${submission.id}/review`, {
            method: "PATCH",
            headers: { "X-Teacher-Key": find("teacher-key").value },
            body: JSON.stringify({ review_status: statusSelect.value, teacher_comment: comment.value }),
          });
          notify("Проверка сохранена");
        } catch (error) {
          notify(error.message, true);
        } finally {
          save.disabled = false;
        }
      });
      item.append(form);
      area.append(item);
    }
  } catch (error) {
    if (version !== state.teacherResultsVersion || !state.teacherOpen) return;
    area.replaceChildren(element("h3", "", "Ответы учеников"), element("p", "muted", error.message));
    notify(error.message, true);
  }
}

function setTeacherOpen(open, target = "teacher-panel") {
  if (state.account?.role === "student") return;
  if (!state.account && !state.legacyTeacherKeyEnabled) {
    openAccountPanelForLogin();
    return;
  }
  state.teacherOpen = open;
  find("teacher-toggle").setAttribute("aria-expanded", String(open));
  find("teacher-panel").classList.toggle("hidden", !open);
  find("review-panel").classList.toggle("hidden", !open);
  find("archive-filter-label").classList.toggle("hidden", !open);
  if (!open) {
    state.teacherResultsVersion++;
    find("teacher-results").replaceChildren(element("p", "muted", "Выберите задание для проверки."));
    find("review-assignment").value = "";
    find("archive-filter").checked = false;
    reloadAssignments().catch((error) => notify(error.message, true));
  } else {
    renderAssignments();
    find(target).scrollIntoView({ behavior: "smooth" });
  }
}
find("teacher-toggle").addEventListener("click", () => setTeacherOpen(!state.teacherOpen));
find("nav-create").addEventListener("click", () => setTeacherOpen(true));
find("nav-review").addEventListener("click", () => setTeacherOpen(true, "review-panel"));
find("review-assignment").addEventListener("change", () => {
  const assignment = state.assignments.find((item) => String(item.id) === find("review-assignment").value);
  if (assignment) showSubmissions(assignment);
  else {
    state.teacherResultsVersion++;
    find("teacher-results").replaceChildren(element("p", "muted", "Выберите задание для проверки."));
  }
});

find("close-answer").addEventListener("click", () => {
  find("answer-panel").classList.add("hidden");
  state.selectedAssignment = null;
});

find("teacher-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const version = state.accountVersion;
  const button = event.currentTarget.querySelector("button[type='submit']");
  button.disabled = true;
  try {
    await request("/api/assignments", {
      method: "POST",
      headers: { "X-Teacher-Key": find("teacher-key").value },
      body: JSON.stringify({
        title: find("new-title").value,
        subject: find("new-subject").value,
        description: find("new-description").value,
        due_at: find("new-due-at").value ? new Date(find("new-due-at").value).toISOString() : null,
        group_ids: audienceForm.payload(),
      }),
    });
    if (version !== state.accountVersion) return;
    audienceForm.reset();
    find("new-title").value = "";
    find("new-subject").value = "";
    find("new-description").value = "";
    find("new-due-at").value = "";
    await reloadAssignments();
    notify("Задание опубликовано!");
  } catch (error) { notify(error.message, true); }
  finally { button.disabled = false; }
});

find("answer-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.selectedAssignment) return;
  if (!state.anonymousSubmissionsEnabled && !state.account) {
    openAccountPanelForLogin();
    notify("Для отправки решения требуется вход ученика.", true);
    return;
  }
  const button = event.currentTarget.querySelector("button[type='submit']");
  button.disabled = true;
  try {
    await request(`/api/assignments/${state.selectedAssignment.id}/submissions`, {
      method: "POST",
      body: JSON.stringify({ student_name: state.account?.role === "student" ? state.account.username : find("student-name").value, answer: find("student-answer").value }),
    });
    find("student-answer").value = "";
    find("answer-panel").classList.add("hidden");
    state.selectedAssignment = null;
    notify("Ответ успешно отправлен!");
    if (state.account?.role === "student") loadMySubmissions().catch((error) => notify(error.message, true));
  } catch (error) { notify(error.message, true); }
  finally { button.disabled = false; }
});


// Keep the invitation in the form only; never put it in URLs or browser storage.
const registrationForm = find("register-form");
const registrationButton = registrationForm.querySelector("button[type='submit']");
const invitationLabel = element("label", "hidden", "Одноразовый код приглашения");
invitationLabel.htmlFor = "register-invitation";
const invitationInput = element("input", "hidden");
invitationInput.id = "register-invitation";
invitationInput.type = "password";
invitationInput.autocomplete = "off";
invitationInput.maxLength = 128;
invitationInput.disabled = true;
registrationForm.insertBefore(invitationLabel, registrationButton);
registrationForm.insertBefore(invitationInput, registrationButton);
// Do not submit until the server's registration policy is known.
registrationButton.disabled = true;

function updateInvitationUI() {
  const required = state.registrationEnabled && state.invitationRequired && !state.account;
  invitationLabel.classList.toggle("hidden", !required);
  invitationInput.classList.toggle("hidden", !required);
  invitationInput.required = required;
  invitationInput.disabled = !required;
  if (!required) invitationInput.value = "";
}

const progressPanel = mountProgressPanel(find, element, request);
const groupPanel = mountGroupPanel(find, element, request, (view) => progressPanel.setGroups(view));
const audienceForm = mountAudienceForm(find, element, request);

function updateAccountUI() {
  const key = state.account ? `${state.account.role}:${state.account.id}` : null;
  const changed = state.accountReady && key !== state.accountKey;
  if (changed) {
    state.accountKey = key;
    state.accountVersion++;
    state.assignmentsVersion++;
    state.assignments = [];
    state.selectedAssignment = null;
    state.teacherOpen = false;
    find("review-panel").classList.add("hidden");
    find("review-assignment").value = "";
    find("password-form").reset();
    find("account-created").textContent = "";
    find("teacher-panel").classList.add("hidden");
    find("teacher-toggle").setAttribute("aria-expanded", "false");
    find("archive-filter-label").classList.add("hidden");
    find("archive-filter").checked = false;
    find("answer-panel").classList.add("hidden");
    find("selected-task").textContent = "";
    find("student-answer").value = "";
    for (const id of ["new-title", "new-subject", "new-description", "new-due-at"]) find(id).value = "";
    find("my-submissions").replaceChildren();
    find("subject-filter").replaceChildren(element("option", "", "Все предметы"));
    find("subject-filter").firstChild.value = "";
    state.subject = "";
    state.search = "";
    find("task-search").value = "";
  }
  groupPanel.setAccount(state.account);
  audienceForm.setAccount(state.account);
  const signedIn = Boolean(state.account);
  const teacher = state.account?.role === "teacher";
  const legacyGuest = !signedIn && state.legacyTeacherKeyEnabled;
  find("workspace-nav").classList.toggle("hidden", !signedIn);
  for (const id of ["nav-create", "nav-review", "nav-reports"]) find(id).classList.toggle("hidden", !teacher);
  find("nav-groups").textContent = teacher ? "Учебные группы" : "Мои группы";
  find("nav-my-results").classList.toggle("hidden", state.account?.role !== "student");
  find("my-results-panel").classList.toggle("hidden", state.account?.role !== "student");
  if (changed && signedIn) loadProfile().catch((error) => notify(error.message, true));
  find("teacher-toggle").classList.toggle("hidden", state.account?.role === "student");
  if (!teacher && !legacyGuest && state.teacherOpen) {
    state.teacherOpen = false;
    find("review-panel").classList.add("hidden");
    find("teacher-panel").classList.add("hidden");
    find("archive-filter-label").classList.add("hidden");
    find("archive-filter").checked = false;
    find("teacher-toggle").setAttribute("aria-expanded", "false");
    reloadAssignments().catch((error) => notify(error.message, true));
  }
  if (!state.anonymousSubmissionsEnabled && !signedIn) {
    state.selectedAssignment = null;
    find("answer-panel").classList.add("hidden");
  }
  if (state.account?.role === "teacher") {
    state.selectedAssignment = null;
    find("answer-panel").classList.add("hidden");
  }
  find("account-guest").classList.toggle("hidden", signedIn);
  find("register-form").classList.toggle("hidden", !state.registrationEnabled);
  updateInvitationUI();
  find("account-signed-in").classList.toggle("hidden", !signedIn);
  find("account-toggle").textContent = signedIn ? "Личный кабинет"
    : (state.registrationEnabled ? "Войти или зарегистрироваться" : "Войти");
  find("account-identity").textContent = signedIn
    ? `Вы вошли как ${state.account.username} (${state.account.role === "teacher" ? "преподаватель" : "ученик"})`
    : "";
  find("teacher-key").required = legacyGuest;
  find("teacher-key").classList.toggle("hidden", !legacyGuest);
  document.querySelector('label[for="teacher-key"]').classList.toggle("hidden", !legacyGuest);
  if (!legacyGuest) find("teacher-key").value = "";
  state.teacherResultsVersion++;
  find("teacher-results").replaceChildren(element("h3", "", "Ответы учеников"));
  find("teacher-key").placeholder = signedIn && state.account.role === "teacher"
    ? "Не нужен: вход преподавателя выполнен" : "Код из конфигурации сервиса";
  find("student-name").required = !signedIn;
  find("student-name").disabled = signedIn;
  find("student-name").value = signedIn && state.account.role === "student" ? state.account.username : "";
  document.querySelector('label[for="student-name"]').classList.toggle("hidden", signedIn);
  find("student-name").classList.toggle("hidden", signedIn);
  renderAssignments();
  if (changed) reloadAssignments().catch((error) => notify(error.message, true));
}

async function loadProfile() {
  const version = state.accountVersion;
  const profile = await request("/api/auth/profile");
  if (version !== state.accountVersion || profile.id !== state.account?.id) return;
  const created = new Date(profile.created_at.replace(" ", "T") + "Z");
  find("account-created").textContent = Number.isNaN(created.getTime()) ? "" :
    "Дата регистрации: " + new Intl.DateTimeFormat("ru-RU", { dateStyle: "long" }).format(created);
}

find("password-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.account) return;
  const form = event.currentTarget;
  const version = state.accountVersion;
  const button = form.querySelector("button[type='submit']");
  if (find("new-password").value !== find("confirm-password").value) {
    notify("Новые пароли не совпадают", true);
    return;
  }
  button.disabled = true;
  try {
    await request("/api/auth/password", { method: "POST", body: JSON.stringify({
      current_password: find("current-password").value, new_password: find("new-password").value,
    }) });
    if (version !== state.accountVersion) return;
    form.reset();
    state.account = null;
    updateAccountUI();
    openAccountPanelForLogin();
    notify("Пароль изменён. Войдите с новым паролем.");
  } catch (error) {
    if (version === state.accountVersion) notify(error.message, true);
  } finally { button.disabled = false; }
});
find("my-results-refresh").addEventListener("click", () => loadMySubmissions().catch((error) => notify(error.message, true)));

let submissionsVersion = 0;
async function loadMySubmissions() {
  const area = find("my-submissions");
  area.replaceChildren();
  if (!state.account || state.account.role !== "student") return;
  area.append(element("p", "muted", "Загружаем решения…"));
  const version = state.accountVersion;
  const requestVersion = ++submissionsVersion;
  const items = await request("/api/me/submissions");
  if (version !== state.accountVersion || requestVersion !== submissionsVersion) return;
  area.replaceChildren();
  if (!items.length) {
    area.append(element("p", "muted", "Вы ещё не отправляли решения из этой учётной записи."));
    return;
  }
  const latest = new Map();
  for (const item of items) {
    if (!latest.has(item.assignment_id) || latest.get(item.assignment_id).id < item.id) latest.set(item.assignment_id, item);
  }
  const counts = { accepted: 0, pending: 0, revision: 0 };
  for (const item of latest.values()) counts[item.review_status in counts ? item.review_status : "pending"]++;
  const summary = element("div", "progress-summary");
  for (const [label, value] of [["Заданий с ответом", latest.size], ["Принято", counts.accepted], ["На проверке", counts.pending], ["На доработку", counts.revision]]) {
    const metric = element("div", "progress-metric");
    metric.append(element("strong", "", String(value)), element("small", "", label));
    summary.append(metric);
  }
  area.append(summary, element("p", "muted", "Сводка по последней отправке каждого задания, включая архив. Несданные задания здесь не учитываются."), element("h3", "", "История отправок"));
  for (const item of items) {
    const card = element("div", "submission-item");
    card.append(element("strong", "", item.assignment_title || `Задание №${item.assignment_id}`));
    if (item.assignment_subject) card.append(element("p", "muted", `Предмет: ${item.assignment_subject}`));
    if (item.assignment_archived) card.append(element("p", "muted", "Задание в архиве"));
    card.append(element("p", "", item.answer));
    const statuses = { pending: "Не проверено", accepted: "Принято", revision: "На доработку" };
    card.append(element("p", "muted", `Проверка: ${statuses[item.review_status] || "Не проверено"}`));
    if (item.teacher_comment) card.append(element("p", "", `Комментарий: ${item.teacher_comment}`));
    area.append(card);
  }
}

async function refreshAccount() {
  try {
    state.account = await request("/api/auth/me");
  } catch (error) {
    if (error.status !== 401) notify(error.message, true);
    state.account = null;
  }
  state.accountReady = true;
  updateAccountUI();
  if (state.account?.role === "student") {
    loadMySubmissions().catch((error) => notify(error.message, true));
  }
}

function openAccountPanelForLogin() {
  const panel = find("account-panel");
  panel.classList.remove("hidden");
  find("account-toggle").setAttribute("aria-expanded", "true");
  panel.scrollIntoView({ behavior: "smooth", block: "start" });
  find("login-name").focus();
}

find("account-toggle").addEventListener("click", () => {
  const panel = find("account-panel");
  panel.classList.toggle("hidden");
  const open = !panel.classList.contains("hidden");
  find("account-toggle").setAttribute("aria-expanded", String(open));
  if (open) panel.scrollIntoView({ behavior: "smooth", block: "start" });
});

find("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("button[type='submit']");
  button.disabled = true;
  try {
    await request("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username: find("login-name").value, password: find("login-password").value }),
    });
    find("login-password").value = "";
    await refreshAccount();
    if (!state.account) throw new Error("Сессия не сохранена. Для локального HTTP установите SESSION_COOKIE_SECURE=false.");
    notify("Вход выполнен");
  } catch (error) { notify(error.message, true); }
  finally { button.disabled = false; }
});

find("register-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("button[type='submit']");
  button.disabled = true;
  try {
    const payload = { username: find("register-name").value, password: find("register-password").value };
    if (state.invitationRequired) payload.invitation = invitationInput.value.trim();
    await request("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    find("login-name").value = find("register-name").value;
    find("login-password").value = "";
    find("register-password").value = "";
    invitationInput.value = "";
    notify("Аккаунт создан. Теперь войдите с выбранным паролем.");
  } catch (error) { notify(error.message, true); }
  finally { button.disabled = false; }
});

find("logout-button").addEventListener("click", async () => {
  try {
    await request("/api/auth/logout", { method: "POST" });
    state.account = null;
    updateAccountUI();
    notify("Вы вышли из учётной записи");
  } catch (error) { notify(error.message, true); }
});

request("/api/config").then((config) => {
  state.legacyTeacherKeyEnabled = Boolean(config.legacy_teacher_key_enabled);
  state.registrationEnabled = Boolean(config.student_registration_enabled);
  state.invitationRequired = Boolean(config.student_invitation_required);
  registrationButton.disabled = !state.registrationEnabled;
  state.anonymousSubmissionsEnabled = Boolean(config.anonymous_submissions_enabled);
  updateAccountUI();
}).catch((error) => notify(error.message, true));
refreshAccount();
