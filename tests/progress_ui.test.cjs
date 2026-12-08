const { test } = require("node:test");
const assert = require("node:assert/strict");
const { createProgressController, mountProgressPanel } = require("../frontend/progress.js");

const teacher = (selected, busy = false) => ({ role: "teacher", selected, busy, error: "" });
function fixture(request) {
  let view;
  const controller = createProgressController(request, (next) => { view = next; });
  return { controller, view: () => view };
}

test("report only loads for a ready teacher group and prevents duplicate requests", async () => {
  let resolve;
  const calls = [];
  const { controller, view } = fixture((url) => {
    calls.push(url);
    return new Promise((done) => { resolve = done; });
  });
  controller.setContext({ role: "student", selected: 3 });
  assert.equal(await controller.load(), false);
  controller.setContext(teacher(3, true));
  assert.equal(await controller.load(), false);
  controller.setContext(teacher(3));
  const pending = controller.load();
  assert.equal(await controller.load(), false);
  assert.deepEqual(calls, ["/api/groups/3/progress"]);
  resolve({ group: { id: 3 } });
  assert.equal(await pending, true);
  assert.equal(view().report.group.id, 3);
});

test("switching groups or logging out discards late private reports", async () => {
  let resolve;
  const { controller, view } = fixture(() => new Promise((done) => { resolve = done; }));
  controller.setContext(teacher(3));
  let pending = controller.load();
  controller.setContext(teacher(4));
  resolve({ group: { id: 3 } });
  assert.equal(await pending, false);
  assert.equal(view().report, null);
  pending = controller.load();
  controller.setContext({ role: null, selected: null });
  resolve({ group: { id: 4 } });
  assert.equal(await pending, false);
  assert.equal(view().teacher, false);
  assert.equal(view().report, null);
});

test("membership changes invalidate report and require explicit refresh", async () => {
  const { controller, view } = fixture(async () => ({ group: { id: 3 } }));
  controller.setContext(teacher(3));
  await controller.load();
  assert.ok(view().report);
  controller.setContext(teacher(3, true));
  assert.equal(view().report, null);
  assert.equal(await controller.load(), false);
  controller.setContext(teacher(3));
  assert.equal(view().report, null);
  assert.equal(await controller.load(), true);
});

test("network errors and wrong group responses clear data and allow retry", async () => {
  let mode = 0;
  const { controller, view } = fixture(async () => {
    if (mode === 0) throw new Error("Ошибка сети");
    return { group: { id: mode === 1 ? 4 : 3 } };
  });
  controller.setContext(teacher(3));
  assert.equal(await controller.load(), false);
  assert.equal(view().error, "Ошибка сети");
  mode = 1;
  assert.equal(await controller.load(), false);
  assert.match(view().error, /другой группы/);
  mode = 2;
  assert.equal(await controller.load(), true);
  assert.equal(view().error, "");
});


test("report selection is independent of the roster and clears on logout", async () => {
  const nodes = new Map();
  function node() {
    return {
      value: "", children: [], events: {},
      classList: { toggle() {}, add() {}, remove() {} },
      append(...children) { this.children.push(...children); },
      replaceChildren() { this.children = []; this.value = ""; },
      removeAttribute() {},
      addEventListener(name, callback) { this.events[name] = callback; },
    };
  }
  const find = (id) => {
    if (!nodes.has(id)) nodes.set(id, node());
    return nodes.get(id);
  };
  const calls = [];
  const panel = mountProgressPanel(find, node, async (url) => {
    calls.push(url);
    throw new Error("synthetic failure");
  });
  const groups = [{ id: 3, name: "Demo A" }, { id: 4, name: "Demo B" }];
  panel.setGroups({ ...teacher(3), groups });
  const select = find("report-group-select");
  assert.equal(select.value, "3");
  select.value = "4";
  select.events.change();
  await find("group-progress-load").events.click();
  assert.deepEqual(calls, ["/api/groups/4/progress"]);
  panel.setGroups({ ...teacher(3, true), groups });
  assert.equal(find("group-progress-load").disabled, true);
  panel.setGroups({ ...teacher(3), groups });
  assert.equal(select.value, "4");
  panel.setGroups({ role: null, groups: [], busy: false, error: "" });
  assert.equal(select.disabled, true);
  assert.equal(find("group-progress-load").disabled, true);
});
