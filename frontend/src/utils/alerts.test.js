// Run with: npm test   (uses Node's built-in test runner, nothing to install)
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  alertCardInfo,
  buildAlertChanges,
  describeAlertSettings,
  parseTarget,
  parseThreshold,
} from "./alerts.js";

const STOCK = { symbol: "AAPL", thresholdPercent: 1, thresholdIsCustom: false, targetPrice: null };

test("a threshold is read as a number, blank means the default", () => {
  assert.deepEqual(parseThreshold("2.5"), { value: 2.5 });
  assert.deepEqual(parseThreshold(" 3 "), { value: 3 });
  assert.deepEqual(parseThreshold(""), { value: null });
});

test("thresholds outside 0.1 to 50 or not numbers are rejected", () => {
  for (const bad of ["0", "0.05", "51", "-2", "abc", "1e999"]) {
    assert.ok(parseThreshold(bad).error, `${bad} should be rejected`);
  }
});

test("a target accepts $ and commas, blank means none", () => {
  assert.deepEqual(parseTarget("$1,250.50"), { value: 1250.5 });
  assert.deepEqual(parseTarget(""), { value: null });
});

test("a target of zero, negative or text is rejected", () => {
  for (const bad of ["0", "-5", "abc", "2000000"]) {
    assert.ok(parseTarget(bad).error, `${bad} should be rejected`);
  }
});

test("saving with nothing changed sends nothing", () => {
  assert.deepEqual(buildAlertChanges(STOCK, "", ""), { changes: {} });
  const custom = { ...STOCK, thresholdPercent: 3, thresholdIsCustom: true };
  assert.deepEqual(buildAlertChanges(custom, "3", ""), { changes: {} });
});

test("only the changed field is sent", () => {
  assert.deepEqual(buildAlertChanges(STOCK, "4", ""), { changes: { thresholdPercent: 4 } });
  assert.deepEqual(buildAlertChanges(STOCK, "", "120"), { changes: { targetPrice: 120 } });
});

test("clearing a field sends null so the server removes it", () => {
  const custom = { ...STOCK, thresholdPercent: 3, thresholdIsCustom: true, targetPrice: 120 };
  assert.deepEqual(buildAlertChanges(custom, "", ""), {
    changes: { thresholdPercent: null, targetPrice: null },
  });
});

test("a triggered target is re-armed by sending its price again", () => {
  const done = { ...STOCK, targetPrice: 120, targetTriggered: true };
  assert.deepEqual(buildAlertChanges(done, "", "120"), { changes: {} }); // plain save: untouched
  assert.deepEqual(buildAlertChanges(done, "", "120", true), { changes: { targetPrice: 120 } });
});

test("a bad value stops the save with a message", () => {
  assert.ok(buildAlertChanges(STOCK, "999", "").error);
  assert.ok(buildAlertChanges(STOCK, "", "nope").error);
});

test("the settings summary says what will alert", () => {
  assert.deepEqual(describeAlertSettings(STOCK), ["Moves ±1% (default)"]);
  const set = {
    ...STOCK,
    thresholdPercent: 2.5,
    thresholdIsCustom: true,
    targetPrice: 150,
    targetDirection: "above",
  };
  assert.deepEqual(describeAlertSettings(set), ["Moves ±2.5%", "Alert when it rises to $150.00"]);
  assert.equal(
    describeAlertSettings({ ...set, targetDirection: "below" })[1],
    "Alert when it falls to $150.00",
  );
  assert.equal(describeAlertSettings({ ...set, targetTriggered: true })[1], "Target $150.00 reached");
});

test("news alerts open the News screen, price alerts open the stock", () => {
  assert.equal(alertCardInfo({ type: "news", symbol: "AAPL" }).to, "/stock/AAPL/news");
  assert.equal(alertCardInfo({ type: "news", symbol: "AAPL" }).tone, "news");
  assert.equal(alertCardInfo({ type: "price", direction: "down", symbol: "AAPL" }).to, "/stock/AAPL");
  assert.equal(alertCardInfo({ direction: "up", symbol: "BRK-B" }).icon, "▲"); // older alerts have no type
  assert.equal(alertCardInfo({ type: "target", direction: "up", symbol: "X" }).label, "Price target");
});

test("each alert kind follows its own switch", async () => {
  const { alertSettingKey } = await import("./alerts.js");
  assert.equal(alertSettingKey({ type: "news" }), "newsAlerts");
  for (const type of ["price", "target", undefined]) {
    assert.equal(alertSettingKey({ type }), "stockAlerts");
  }
});
