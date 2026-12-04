// Account data for the Profile screen: who is signed in, and notification settings.
// Talks to the FastAPI backend (/api/me ...) with the user's Firebase token.
import { apiFetch } from "../api/client";

/** @typedef {{ uid: string, name: string, email: string }} Account */

/** The signed-in user's name and email. The API never returns a password or hash. */
export function getAccount() {
  return apiFetch("/api/me");
}

/**
 * The alert types a user can turn on or off. `key` is the name the API saves it under.
 * Add a toggle here and in backend/app/services/notification_settings.py (ALERT_TYPES).
 */
export const ALERT_TYPES = [
  {
    key: "stockAlerts",
    label: "Stock alerts",
    description: "When a stock on your watchlist moves past your alert threshold.",
  },
];

/** @returns {Promise<Record<string, boolean>>} e.g. { stockAlerts: true } */
export function getNotificationSettings() {
  return apiFetch("/api/me/notification-settings");
}

/** Saves the toggles in `changes` and returns every setting as it is now saved. */
export function saveNotificationSettings(changes) {
  return apiFetch("/api/me/notification-settings", {
    method: "PUT",
    body: JSON.stringify(changes),
  });
}
