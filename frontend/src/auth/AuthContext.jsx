import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { onAuthStateChanged } from "firebase/auth";
import { useNavigate } from "react-router-dom";
import { auth } from "./firebase";
import { getNotificationSettings } from "../services/accountservice";
import { getAlerts } from "../services/stockservice";
import { alertCardInfo, alertSettingKey } from "../utils/alerts";
import {
  requestNotificationPermission,
  showStockNotification,
} from "../services/notificationService";

const AuthContext = createContext({
  user: null,
  loading: true,
  unreadAlerts: 0,
  markAlertsRead: () => {},
});

// ---- "Unread" alerts: alerts newer than the newest one the user has already seen ----
// Only the alerts' own (server) times are compared, so the device clock does not matter.
// The "seen up to" time is kept in this browser, so each device tracks its own unread.
const seenKey = (uid) => `midas:alertsSeenUpTo:${uid}`;

function loadSeenUpTo(uid) {
  try {
    const stored = localStorage.getItem(seenKey(uid));
    const value = stored === null ? NaN : Number(stored);
    return Number.isFinite(value) ? value : null; // null = never saved on this device
  } catch {
    return null;
  }
}

function saveSeenUpTo(uid, time) {
  try {
    localStorage.setItem(seenKey(uid), String(time));
  } catch {
    // Storage blocked: the badge just starts fresh next time
  }
}

const newestAlertTime = (alerts) =>
  alerts.reduce((max, alert) => {
    const time = Date.parse(alert.time);
    return Number.isNaN(time) ? max : Math.max(max, time);
  }, 0);

const countUnread = (alerts, seenUpTo) =>
  alerts.filter((alert) => Date.parse(alert.time) > seenUpTo).length;

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true); // true until Firebase has checked the saved session

  const previousAlertIds = useRef(new Set());
  const alertsInitialized = useRef(false);

  const [unreadAlerts, setUnreadAlerts] = useState(0);
  const seenUpTo = useRef(null); // time of the newest alert the user has seen
  const latestAlerts = useRef([]); // the alerts from the most recent check

  // Tapping a notification opens that stock. Kept in a ref so the alert polling below
  // does not restart every time the page changes.
  const navigate = useNavigate();
  const navigateRef = useRef(navigate);
  useEffect(() => {
    navigateRef.current = navigate;
  }, [navigate]);

  useEffect(() => {
    return onAuthStateChanged(auth, (u) => {
      setUser(u);
      setLoading(false);
    });
  }, []);

  useEffect(() => {
    if (!user) {
      alertsInitialized.current = false;
      previousAlertIds.current = new Set();
      seenUpTo.current = null;
      latestAlerts.current = [];
      return;
    }

    seenUpTo.current = loadSeenUpTo(user.uid);

    // Shows a notification for each alert, unless the user turned that kind of alert off
    // in Profile > Notification Settings (price alerts and news alerts have separate
    // switches). The server already stops making alerts when they are off; this also
    // covers an alert made a moment before the switch was flipped.
    const notifyAbout = async (newAlerts) => {
      if (newAlerts.length === 0) return;

      let settings;
      try {
        settings = await getNotificationSettings();
      } catch {
        return; // cannot confirm the user wants alerts, so stay quiet
      }

      for (const alert of newAlerts) {
        if (!settings[alertSettingKey(alert)]) continue;
        showStockNotification(alert.symbol, alert.message, () =>
          navigateRef.current(alertCardInfo(alert).to),
        );
      }
    };

    const checkAlerts = async () => {
      try {
        const alerts = await getAlerts(50);

        // First time on this device: everything already there counts as read, so the
        // badge only ever shows alerts that arrive from now on.
        if (seenUpTo.current === null) {
          seenUpTo.current = newestAlertTime(alerts);
          saveSeenUpTo(user.uid, seenUpTo.current);
        }
        latestAlerts.current = alerts;
        setUnreadAlerts(countUnread(alerts, seenUpTo.current));

        const currentIds = new Set(
          alerts.map((alert) => alert.id)
        );

        let newAlerts;

        if (!alertsInitialized.current) {
          // First load: notify only alerts created very recently.
          const now = Date.now();

          newAlerts = alerts.filter((alert) => {
            const alertTime = Date.parse(alert.time);
            return !Number.isNaN(alertTime) && now - alertTime < 70000;
          });

          alertsInitialized.current = true;
        } else {
          newAlerts = alerts.filter(
            (alert) => !previousAlertIds.current.has(alert.id)
          );
        }

        previousAlertIds.current = currentIds;

        await notifyAbout(newAlerts);
      } catch {
        // Do not break MIDAS if alert checking fails.
      }
    };

    void requestNotificationPermission();

    checkAlerts();

    const interval = setInterval(checkAlerts, 60000);

    return () => clearInterval(interval);
  }, [user]);

  // Called by the Watchlist screen with the alerts it is showing: they are now read.
  const markAlertsRead = useCallback(
    (shownAlerts = latestAlerts.current) => {
      if (!user) return;
      const newest = newestAlertTime(shownAlerts);
      if (newest > (seenUpTo.current ?? -1)) {
        seenUpTo.current = newest;
        saveSeenUpTo(user.uid, newest);
      }
      setUnreadAlerts(countUnread(latestAlerts.current, seenUpTo.current ?? 0));
    },
    [user],
  );

  return (
    <AuthContext.Provider
      value={{ user, loading, unreadAlerts: user ? unreadAlerts : 0, markAlertsRead }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);