import { createContext, useContext, useEffect, useRef, useState } from "react";
import { onAuthStateChanged } from "firebase/auth";
import { auth } from "./firebase";
import { getAlerts } from "../services/stockservice";
import {
  requestNotificationPermission,
  showStockNotification,
} from "../services/notificationService";

const AuthContext = createContext({ user: null, loading: true });

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true); // true until Firebase has checked the saved session

  const previousAlertIds = useRef(new Set());
  const alertsInitialized = useRef(false);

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
      return;
    }

    const checkAlerts = async () => {
      try {
        const alerts = await getAlerts(50);

        const currentIds = new Set(
          alerts.map((alert) => alert.id)
        );

        // First load: notify only alerts created very recently.
        if (!alertsInitialized.current) {
          const now = Date.now();

          for (const alert of alerts) {
            const alertTime = Date.parse(alert.time);

            // Notify only alerts created very recently.
            if (!Number.isNaN(alertTime) && now - alertTime < 70000) {
              showStockNotification(
                alert.symbol,
                alert.message,
              );
            }
          }

          previousAlertIds.current = currentIds;
          alertsInitialized.current = true;
          return;
        }

        for (const alert of alerts) {
          if (!previousAlertIds.current.has(alert.id)) {
            showStockNotification(
              alert.symbol,
              alert.message,
            );
          }
        }

        previousAlertIds.current = currentIds;
      } catch {
        // Do not break MIDAS if alert checking fails.
      }
    };

    void requestNotificationPermission();

    checkAlerts();

    const interval = setInterval(checkAlerts, 60000);

    return () => clearInterval(interval);
  }, [user]);

  return <AuthContext.Provider value={{ user, loading }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);