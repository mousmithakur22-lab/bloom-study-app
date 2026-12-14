(() => {
  // Older Android WebViews lack replaceChildren. BLOOM passes fresh nodes.
  if (typeof Element !== "undefined" && !Element.prototype.replaceChildren) {
    Object.defineProperty(Element.prototype, "replaceChildren", {
      configurable: true, writable: true,
      value(...nodes) {
        this.textContent = "";
        this.append(...nodes);
      }
    });
  }
  const userId = document.body?.dataset.userId;
  if (window.BLOOMDevice) {
    document.querySelector('.brand')?.addEventListener('contextmenu', event => {
      event.preventDefault();
      location.href = userId ? '/device-settings' : '/restore';
    });
  }
  try {
    if (userId) localStorage.setItem("bloom-offline-user-id", userId);
    else localStorage.removeItem("bloom-offline-user-id");
  } catch { /* Continue online when browser storage is blocked. */ }

  if (!window.BLOOMDevice && "serviceWorker" in navigator && window.isSecureContext) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/service-worker.js", { scope: "/" }).catch(() => {});
    });
  }

  const status = document.getElementById("network-status");
  if (status) {
    const update = () => { status.textContent = navigator.onLine ? "Online notes ready" : "Offline mode: saved notes are available"; };
    update();
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
  }

  const notificationButton = document.getElementById("enable-notifications");
  const alertRegion = document.getElementById("reminder-alerts");
  if (notificationButton && "Notification" in window) {
    notificationButton.addEventListener("click", async () => {
      const permission = await Notification.requestPermission();
      notificationButton.textContent = permission === "granted" ? "Browser reminders enabled" : "Browser permission not granted";
      notificationButton.disabled = permission === "granted";
      if (permission === "granted") checkReminders();
    });
  }

  async function checkReminders() {
    if (!alertRegion) return;
    try {
      const response = await fetch("/tasks/api/reminders/due", { credentials: "same-origin" });
      if (!response.ok) return;
      const reminders = await response.json();
      for (const reminder of reminders) {
        const key = `bloom-reminder-${reminder.id}`;
        if (alertRegion.querySelector(`[data-reminder-id="${reminder.id}"]`)) continue;
        const item = document.createElement("p");
        item.className = "reminder-toast";
        item.dataset.reminderId = reminder.id;
        const text = document.createElement("span");
        text.textContent = `Reminder: ${reminder.title}${reminder.due_at ? ` · due ${reminder.due_at.replace("T", " ")}` : ""}`;
        const dismiss = document.createElement("button");
        dismiss.type = "button";
        dismiss.className = "reminder-dismiss";
        dismiss.textContent = "Dismiss";
        dismiss.addEventListener("click", async () => {
          const csrf = document.querySelector('input[name="csrf_token"]')?.value || "";
          const result = await fetch(`/tasks/api/reminders/${reminder.id}/dismiss`, {
            method: "POST", credentials: "same-origin",
            headers: { "Content-Type": "application/x-www-form-urlencoded" },
            body: new URLSearchParams({ csrf_token: csrf })
          });
          if (result.ok) item.remove();
        });
        item.append(text, dismiss);
        alertRegion.append(item);
        if ("Notification" in window && Notification.permission === "granted" && !sessionStorage.getItem(key)) {
          const message = new Notification("BLOOM task reminder", { body: text.textContent });
          message.onclick = () => window.focus();
          sessionStorage.setItem(key, "1");
        }
      }
    } catch (_error) {
      // Reminders are retried on the next poll when the network is available.
    }
  }
  if (alertRegion) {
    checkReminders();
    window.setInterval(checkReminders, 60000);
  }

  document.querySelectorAll(".focus-timer").forEach((button) => {
    const display = button.parentElement.querySelector(".focus-time");
    let interval = null;
    let remaining = 0;
    const render = () => {
      const minutes = Math.floor(remaining / 60).toString().padStart(2, "0");
      const seconds = (remaining % 60).toString().padStart(2, "0");
      display.textContent = `${minutes}:${seconds}`;
    };
    const startTimer = (seconds, kind) => {
      window.clearInterval(interval);
      remaining = seconds;
      button.dataset.state = kind;
      button.textContent = kind === "focus" ? "Focus in progress" : "Break in progress";
      button.disabled = true;
      render();
      interval = window.setInterval(() => {
        remaining -= 1;
        render();
        if (remaining <= 0) {
          window.clearInterval(interval);
          button.disabled = false;
          button.dataset.state = kind === "focus" ? "focus-done" : "break-done";
          button.textContent = kind === "focus" ? "Focus complete - start break" : "Break complete - start focus";
          if ("Notification" in window && Notification.permission === "granted") {
            new Notification(kind === "focus" ? "Focus block complete" : "Break complete", {
              body: kind === "focus" ? "Take a 5-minute break." : "Ready for the next focus block?"
            });
          }
        }
      }, 1000);
    };
    button.addEventListener("click", () => {
      const state = button.dataset.state || "idle";
      if (state === "focus-done") startTimer(5 * 60, "break");
      else if (state === "break-done") startTimer(Number(button.dataset.focusMinutes) * 60, "focus");
      else startTimer(Number(button.dataset.focusMinutes) * 60, "focus");
    });
    display.textContent = `${button.dataset.focusMinutes}:00`;
  });
})();
