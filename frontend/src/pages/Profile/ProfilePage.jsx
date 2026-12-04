import { useState } from "react";
import ConfirmModal from "../../components/Modal/ConfirmModal";
import { useAsync } from "../../hooks/useAsync";
import {
  ALERT_TYPES,
  getAccount,
  getNotificationSettings,
  saveNotificationSettings,
} from "../../services/accountservice";
import "./ProfilePage.css";

/**
 * Profile screen: account info (PROF-01), notification settings (PROF-02) and Log Out
 * with a confirmation (AUTH-05).
 *
 * `onLogOut` should clear the session and send the user to the Login screen.
 */
export default function ProfilePage({ onLogOut }) {
  const account = useAsync(() => getAccount(), []);

  return (
    <main className="page profile">
      <h1 className="page-title">Profile</h1>

      <AccountCard state={account} />

      <section className="section" aria-labelledby="notif-title">
        <div className="section__header">
          <h2 className="section__title" id="notif-title">
            Notification Settings
          </h2>
        </div>
        <NotificationSettings />
      </section>

      <LogOutButton onLogOut={onLogOut} />
    </main>
  );
}

/* ---------- Account info ---------- */

function AccountCard({ state }) {
  const { data, loading, error, reload } = state;

  if (error) {
    return (
      <div className="card error-state" role="alert">
        Couldn&apos;t load your account.
        <br />
        <button type="button" onClick={reload}>
          Retry
        </button>
      </div>
    );
  }

  if (loading || !data) {
    return (
      <div className="card profile__account" aria-busy="true" aria-label="Loading account">
        <div className="skeleton profile__avatar" />
        <div className="profile__details">
          <div className="skeleton" style={{ height: 18, width: "55%" }} />
          <div className="skeleton" style={{ height: 14, width: "75%", marginTop: 8 }} />
        </div>
      </div>
    );
  }

  const initial = (data.name || data.email || "?").trim().charAt(0).toUpperCase();

  return (
    <div className="card profile__account">
      <div className="profile__avatar" aria-hidden="true">
        {initial}
      </div>
      <div className="profile__details">
        <p className="profile__name">{data.name || "Name not set"}</p>
        <p className="profile__email">{data.email}</p>
      </div>
    </div>
  );
}

/* ---------- Notification settings ---------- */

function NotificationSettings() {
  const settings = useAsync(() => getNotificationSettings(), []);
  const [saving, setSaving] = useState({}); // toggles with a save in progress
  const [error, setError] = useState("");
  // Values shown while/after a change, so a toggle responds at once
  const [overrides, setOverrides] = useState({});

  const { data, loading, error: loadError, reload } = settings;

  if (loadError) {
    return (
      <div className="card error-state" role="alert">
        Couldn&apos;t load your notification settings.
        <br />
        <button type="button" onClick={reload}>
          Retry
        </button>
      </div>
    );
  }

  if (loading && !data) {
    return (
      <div className="list-card" aria-busy="true" aria-label="Loading notification settings">
        {ALERT_TYPES.map(({ key }) => (
          <div key={key} className="profile__setting">
            <div className="skeleton" style={{ height: 36, width: "100%" }} />
          </div>
        ))}
      </div>
    );
  }

  const valueOf = (key) => (key in overrides ? overrides[key] : data?.[key] ?? true);

  const toggle = async (key) => {
    const next = !valueOf(key);
    setError("");
    setOverrides((o) => ({ ...o, [key]: next }));
    setSaving((s) => ({ ...s, [key]: true }));
    try {
      const saved = await saveNotificationSettings({ [key]: next });
      setOverrides((o) => ({ ...o, [key]: saved[key] }));
    } catch {
      // Put the switch back so the screen never shows something that was not saved
      setOverrides((o) => ({ ...o, [key]: !next }));
      setError("Couldn't save that change. Please try again.");
    } finally {
      setSaving((s) => ({ ...s, [key]: false }));
    }
  };

  return (
    <>
      <div className="list-card">
        {ALERT_TYPES.map(({ key, label, description }) => {
          const on = valueOf(key);
          return (
            <div className="profile__setting" key={key}>
              <div className="profile__setting-text">
                <span className="profile__setting-label" id={`setting-${key}`}>
                  {label}
                </span>
                <span className="profile__setting-desc">{description}</span>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={on}
                aria-labelledby={`setting-${key}`}
                className={`switch${on ? " is-on" : ""}`}
                disabled={!!saving[key]}
                onClick={() => toggle(key)}
              >
                <span className="switch__thumb" />
              </button>
            </div>
          );
        })}
      </div>
      {error && (
        <p className="profile__error" role="alert">
          {error}
        </p>
      )}
    </>
  );
}

/* ---------- Log out (with confirmation) ---------- */

function LogOutButton({ onLogOut }) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const confirm = async () => {
    setBusy(true);
    setError("");
    try {
      await onLogOut(); // clears the session and goes to Login
    } catch {
      setBusy(false);
      setConfirming(false);
      setError("Couldn't log you out. Please try again.");
    }
    // On success this screen is replaced by Login, so there is nothing more to reset
  };

  return (
    <>
      <button
        type="button"
        className="btn btn--outline profile__logout"
        onClick={() => setConfirming(true)}
      >
        Log Out
      </button>
      {error && (
        <p className="profile__error" role="alert">
          {error}
        </p>
      )}

      <ConfirmModal
        open={confirming}
        title="Are you sure you want to log out?"
        confirmLabel="Confirm"
        cancelLabel="Cancel"
        busy={busy}
        onConfirm={confirm}
        onCancel={() => setConfirming(false)}
      />
    </>
  );
}
