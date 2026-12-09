// Pure helpers for alert settings and alert cards (no React), so they can be tested alone.
import { formatPrice } from "./format.js";

// Keep these in line with the limits in backend/app/main.py (WatchlistAlertSettings)
export const MIN_THRESHOLD_PERCENT = 0.1;
export const MAX_THRESHOLD_PERCENT = 50;
export const MAX_TARGET_PRICE = 1_000_000;

const toNumber = (text) => {
  const clean = String(text ?? "").trim().replace(/^\$/, "").replace(/,/g, "");
  if (clean === "") return { empty: true };
  const value = Number(clean);
  return Number.isFinite(value) ? { value } : { invalid: true };
};

/** "2.5" -> { value: 2.5 }, "" -> { value: null } (use the default), junk -> { error } */
export function parseThreshold(text) {
  const n = toNumber(text);
  if (n.empty) return { value: null };
  if (n.invalid || n.value < MIN_THRESHOLD_PERCENT || n.value > MAX_THRESHOLD_PERCENT) {
    return { error: `Enter a percent from ${MIN_THRESHOLD_PERCENT} to ${MAX_THRESHOLD_PERCENT}.` };
  }
  return { value: n.value };
}

/** "$150.25" -> { value: 150.25 }, "" -> { value: null } (no target), junk -> { error } */
export function parseTarget(text) {
  const n = toNumber(text);
  if (n.empty) return { value: null };
  if (n.invalid || n.value <= 0 || n.value > MAX_TARGET_PRICE) {
    return { error: "Enter a price above $0." };
  }
  return { value: n.value };
}

/**
 * The fields to send when the user presses Save: only what actually changed.
 * An untouched target that already fired is left alone; typing the same price again
 * (or a new one) re-arms it, which is how a triggered target is reset.
 * @returns {{ changes: object } | { error: string }}
 */
export function buildAlertChanges(stock, thresholdText, targetText, rearm = false) {
  const threshold = parseThreshold(thresholdText);
  if (threshold.error) return { error: threshold.error };
  const target = parseTarget(targetText);
  if (target.error) return { error: target.error };

  const changes = {};
  const currentThreshold = stock.thresholdIsCustom ? stock.thresholdPercent : null;
  if (threshold.value !== currentThreshold) changes.thresholdPercent = threshold.value;

  const currentTarget = stock.targetPrice ?? null;
  const targetChanged = target.value !== currentTarget;
  if (targetChanged || (rearm && target.value !== null)) changes.targetPrice = target.value;

  return { changes };
}

/** Short lines describing a stock's alert settings, e.g. ["Moves ±2%", "Target $150.00"] */
export function describeAlertSettings(stock) {
  const lines = [`Moves ±${+stock.thresholdPercent}%${stock.thresholdIsCustom ? "" : " (default)"}`];
  if (stock.targetPrice != null) {
    const price = formatPrice(stock.targetPrice);
    if (stock.targetTriggered) {
      lines.push(`Target ${price} reached`);
    } else {
      const way = stock.targetDirection === "below" ? "falls to" : "rises to";
      lines.push(`Alert when it ${way} ${price}`);
    }
  }
  return lines;
}

/**
 * How an alert card looks and where it goes.
 * News alerts open that stock's News screen; price alerts open the stock.
 */
export function alertCardInfo(alert) {
  const symbol = encodeURIComponent(alert.symbol ?? "");
  if (alert.type === "news") {
    return { tone: "news", icon: "N", label: "News", to: `/stock/${symbol}/news` };
  }
  const tone = alert.direction === "down" ? "down" : "up";
  return {
    tone,
    icon: tone === "up" ? "▲" : "▼",
    label: alert.type === "target" ? "Price target" : null,
    to: `/stock/${symbol}`,
  };
}

/** Which Profile switch controls this kind of alert */
export const alertSettingKey = (alert) => (alert.type === "news" ? "newsAlerts" : "stockAlerts");
