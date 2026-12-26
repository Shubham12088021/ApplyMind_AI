import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { groups, groupTarget, statuses, money, periodParams } from "./utils.js";
describe("backend status mapping", () => {
  it("maps every status to exactly one Kanban column", () =>
    assert.deepEqual(groups.flatMap((g) => g[1]).sort(), [...statuses].sort()));
  it("uses valid transition targets", () => {
    for (const [name] of groups)
      assert.ok(statuses.includes(groupTarget(name)));
  });
  it("formats missing and actual compensation", () => {
    assert.equal(money({}), "—");
    assert.match(money({ stipend: "35000", currency: "INR" }), /35,000/);
  });
  it("preserves all-time query without filters", () =>
    assert.deepEqual(periodParams("All time"), {}));
});
