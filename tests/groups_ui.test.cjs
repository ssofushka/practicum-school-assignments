const { test } = require("node:test");
const assert = require("node:assert/strict");
const { createGroupController } = require("../frontend/groups.js");

const teacher = { id: 1, role: "teacher" };
const student = { id: 2, role: "student" };
const group = { id: 7, name: "Демо 7А" };
const member = { id: 2, username: "demo_student" };

function fixture(request) {
  let view;
  const controller = createGroupController(request, (next) => { view = next; });
  return { controller, view: () => view };
}

test("teacher creates groups, selects a roster and changes membership", async () => {
  let groups = [], members = [];
  const calls = [];
  const { controller, view } = fixture(async (path, options = {}) => {
    calls.push([path, options.method || "GET"]);
    if (path === "/api/groups") {
      if (options.method === "POST") {
        assert.deepEqual(JSON.parse(options.body), { name: group.name });
        groups = [group];
        return group;
      }
      return groups;
    }
    if (options.method === "POST") {
      assert.deepEqual(JSON.parse(options.body), { username: member.username });
      members = [member];
    } else if (options.method === "DELETE") {
      assert.equal(path, "/api/groups/7/members/2");
      members = [];
    }
    return members;
  });
  await controller.setAccount(teacher);
  assert.equal(view().selected, null);
  assert.equal(await controller.create(group.name), true);
  assert.equal(view().selected, 7);
  await controller.select(7);
  await controller.add(member.username);
  assert.deepEqual(view().members, [member]);
  await controller.remove(2);
  assert.deepEqual(view().members, []);
  assert.equal(calls.filter(([, method]) => method === "POST").length, 2);
});

test("student sees only groups and cannot invoke teacher operations", async () => {
  const calls = [];
  const { controller, view } = fixture(async (path) => { calls.push(path); return [group]; });
  await controller.setAccount(student);
  assert.deepEqual(view().groups, [group]);
  assert.equal(await controller.create("Other"), false);
  assert.equal(await controller.select(7), false);
  assert.equal(await controller.add("demo_student"), false);
  assert.equal(await controller.remove(2), false);
  assert.deepEqual(calls, ["/api/groups"]);
  await controller.setAccount(null);
  assert.deepEqual(view().groups, []);
  assert.equal(view().role, null);
});

test("late teacher roster cannot appear after switching accounts", async () => {
  let finishRoster;
  let rosterStarted;
  const started = new Promise((resolve) => { rosterStarted = resolve; });
  let lists = 0;
  const { controller, view } = fixture(async (path) => {
    if (path === "/api/groups") return ++lists === 1 ? [group] : [];
    return new Promise((resolve) => { finishRoster = resolve; rosterStarted(); });
  });
  const old = controller.setAccount(teacher);
  await started;
  await controller.setAccount(student);
  finishRoster([member]);
  await old;
  assert.equal(view().role, "student");
  assert.deepEqual(view().groups, []);
  assert.deepEqual(view().members, []);
  assert.equal(view().busy, false);
});

test("busy requests cannot be duplicated and errors permit retry", async () => {
  let finish;
  let count = 0;
  const { controller, view } = fixture(async () => {
    if (++count === 1) return new Promise((resolve, reject) => { finish = reject; });
    return [];
  });
  const first = controller.setAccount(teacher);
  assert.equal(await controller.refresh(), false);
  finish(new Error("Ошибка сети"));
  assert.equal(await first, false);
  assert.equal(view().error, "Ошибка сети");
  assert.equal(await controller.refresh(), true);
  assert.equal(view().error, "");
  assert.equal(view().busy, false);
  assert.equal(count, 2);
});

test("invitation is scoped to selected group and cleared on refresh", async () => {
  const calls = [];
  const { controller, view } = fixture(async (path, options) => {
    calls.push([path, options?.method]);
    if (path === "/api/groups") return [group];
    if (path.endsWith("/invitations")) return { invitation: "synthetic-code", expires_in: 86400 };
    return [];
  });
  await controller.setAccount(teacher);
  assert.equal(await controller.invite(), true);
  assert.deepEqual(calls.at(-1), ["/api/groups/7/invitations", "POST"]);
  assert.equal(view().invitation.invitation, "synthetic-code");
  await controller.refresh();
  assert.equal(view().invitation, null);
  await controller.setAccount(student);
  assert.equal(await controller.invite(), false);
});

test("late invitation response cannot leak across account changes", async () => {
  let finish;
  const { controller, view } = fixture(async (path) => {
    if (path === "/api/groups") return [group];
    if (path.endsWith("/invitations")) return new Promise(resolve => { finish = resolve; });
    return [];
  });
  await controller.setAccount(teacher);
  const pending = controller.invite();
  await controller.setAccount(null);
  finish({ invitation: "synthetic-code", expires_in: 86400 });
  assert.equal(await pending, false);
  assert.equal(view().invitation, null);
});
