import { useEffect, useRef, useState } from "react";
import { updateWatchlistAlerts } from "../../services/stockservice";
import {
  MAX_THRESHOLD_PERCENT,
  MIN_THRESHOLD_PERCENT,
  buildAlertChanges,
} from "../../utils/alerts";
import { formatPrice } from "../../utils/format";
import "../Modal/ConfirmModal.css";
import "./AlertSettingsModal.css";

/**
 * Popup for one watchlist stock's price alert settings:
 *  - the percent move that makes an alert (blank = the default)
 *  - an optional one-time target price (blank = none)
 */
export default function AlertSettingsModal({ stock, defaultThreshold = 1, onSaved, onClose }) {
  const [threshold, setThreshold] = useState(
    stock.thresholdIsCustom ? String(stock.thresholdPercent) : "",
  );
  const [target, setTarget] = useState(stock.targetPrice != null ? String(stock.targetPrice) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const firstField = useRef(null);

  useEffect(() => {
    firstField.current?.focus();
    const onKey = (e) => e.key === "Escape" && !busy && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  const retargeting = stock.targetPrice != null && stock.targetTriggered;

  const save = async (e) => {
    e.preventDefault();
    // A target that already fired is re-armed by saving it again
    const result = buildAlertChanges(stock, threshold, target, retargeting);
    if (result.error) {
      setError(result.error);
      return;
    }
    if (Object.keys(result.changes).length === 0) {
      onClose();
      return;
    }
    setBusy(true);
    setError("");
    try {
      await updateWatchlistAlerts(stock.symbol, result.changes);
      onSaved();
    } catch (err) {
      setError(err.message || "Couldn't save. Please try again.");
      setBusy(false);
    }
  };

  return (
    <div className="modal-overlay" onClick={() => !busy && onClose()}>
      <form
        className="modal alert-settings"
        role="dialog"
        aria-modal="true"
        aria-labelledby="alert-settings-title"
        onClick={(e) => e.stopPropagation()}
        onSubmit={save}
        noValidate
      >
        <h2 id="alert-settings-title" className="modal__title alert-settings__title">
          {stock.symbol} price alerts
        </h2>

        <label className="alert-settings__field">
          <span className="alert-settings__label">Alert when it moves by</span>
          <span className="alert-settings__input-wrap">
            <input
              ref={firstField}
              className="alert-settings__input"
              type="text"
              inputMode="decimal"
              value={threshold}
              placeholder={String(defaultThreshold)}
              onChange={(e) => setThreshold(e.target.value)}
              aria-describedby="threshold-hint"
            />
            <span className="alert-settings__unit">%</span>
          </span>
          <span id="threshold-hint" className="alert-settings__hint">
            Up or down from the day&apos;s starting price, {MIN_THRESHOLD_PERCENT} to{" "}
            {MAX_THRESHOLD_PERCENT}. Leave blank for the default ({defaultThreshold}%).
          </span>
        </label>

        <label className="alert-settings__field">
          <span className="alert-settings__label">Target price</span>
          <span className="alert-settings__input-wrap">
            <span className="alert-settings__unit">$</span>
            <input
              className="alert-settings__input"
              type="text"
              inputMode="decimal"
              value={target}
              placeholder="None"
              onChange={(e) => setTarget(e.target.value)}
              aria-describedby="target-hint"
            />
          </span>
          <span id="target-hint" className="alert-settings__hint">
            {retargeting
              ? `Your ${formatPrice(stock.targetPrice)} target was reached. Save to set it again, or enter a new price.`
              : "One alert when the price reaches this, then it switches off. Leave blank for none."}
          </span>
        </label>

        {error && (
          <p className="alert-settings__error" role="alert">
            {error}
          </p>
        )}

        <div className="modal__actions">
          <button type="button" className="btn btn--ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" className="btn btn--primary" disabled={busy}>
            {busy ? "…" : "Save"}
          </button>
        </div>
      </form>
    </div>
  );
}
