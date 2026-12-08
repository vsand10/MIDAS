export async function requestNotificationPermission() {
  if (!("Notification" in window)) {
    return false;
  }

  if (Notification.permission === "granted") {
    return true;
  }

  if (Notification.permission === "denied") {
    return false;
  }

  const permission = await Notification.requestPermission();

  return permission === "granted";
}


/**
 * Shows a browser notification for a stock alert.
 * `onOpen` runs when the user taps the notification (used to open Stock Detail).
 */
export function showStockNotification(symbol, message, onOpen) {
  if (!("Notification" in window)) {
    return;
  }

  if (Notification.permission !== "granted") {
    return;
  }

  const notification = new Notification(`${symbol} Stock Alert`, {
    body: message,
  });

  notification.onclick = (event) => {
    event.preventDefault(); // do not let the browser open its own tab
    window.focus(); // bring MIDAS to the front
    notification.close();
    onOpen?.();
  };
}
