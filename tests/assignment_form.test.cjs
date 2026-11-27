const { test } = require("node:test");
const assert = require("node:assert/strict");
const { createAudienceController } = require("../frontend/assignment-form.js");

const teacher = { id: 1, role: "teacher" };
const groups = [{ id: 3, name: "Демо 7А" }, { id: 8, name: "Демо 7Б" }];

function fixture(request) {
  let view;
  const controller = createAudienceController(request, (next) => { view = next; });
  return { controller, view: () => view };
}

test("public mode is explicit; group mode requires at least one selected group", async () => {
  const { controller } = fixture(async () => groups);
  assert.deepEqual(controller.payload(), []);
  controller.setAccount(teacher);
  await controller.toggle(true);
  assert.throws(() => controller.payload(), /Выберите/);
  controller.select(8, true);
  controller.select(3, true);
  controller.select(999, true);
  assert.deepEqual(controller.payload(), [3, 8]);
  controller.select(3, false);
  assert.deepEqual(controller.payload(), [8]);
  controller.toggle(false);
  assert.deepEqual(controller.payload(), []);
});

test("failed group loading never falls back to public publication", async () => {
  let failed = true;
  const { controller, view } = fixture(async () => {
    if (failed) throw new Error("Ошибка сети");
    return groups;
  });
  controller.setAccount(teacher);
  await controller.toggle(true);
  assert.equal(view().error, "Ошибка сети");
  assert.throws(() => controller.payload(), /загрузите/);
  failed = false;
  await controller.refresh();
  controller.select(3, true);
  assert.deepEqual(controller.payload(), [3]);
});

test("late responses and selections are cleared when switching accounts", async () => {
  let finish;
  const { controller, view } = fixture(() => new Promise((resolve) => { finish = resolve; }));
  controller.setAccount(teacher);
  const pending = controller.toggle(true);
  assert.throws(() => controller.payload(), /загрузите/);
  controller.setAccount({ id: 2, role: "student" });
  finish(groups);
  await pending;
  assert.equal(view().teacher, false);
  assert.deepEqual(view().groups, []);
  assert.deepEqual(controller.payload(), []);
  controller.setAccount({ id: 3, role: "teacher" });
  assert.equal(view().enabled, false);
  assert.deepEqual(view().groups, []);
});

test("refresh removes vanished groups and reset clears the selection", async () => {
  let available = groups;
  const { controller } = fixture(async () => available);
  controller.setAccount(teacher);
  await controller.toggle(true);
  controller.select(3, true);
  controller.select(8, true);
  available = [groups[1]];
  await controller.refresh();
  assert.deepEqual(controller.payload(), [8]);
  controller.reset();
  assert.deepEqual(controller.payload(), []);
});
