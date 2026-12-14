(() => {
  const DB_NAME = "bloom-offline-notes";
  const STORE = "notes";

  function openDatabase() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains(STORE)) db.createObjectStore(STORE, { keyPath: "key" });
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  async function saveNote(card, button) {
    button.disabled = true;
    const label = button.textContent;
    button.textContent = "Saving…";
    try {
      const response = await fetch(card.dataset.downloadUrl, { credentials: "same-origin" });
      if (response.redirected || !response.ok || !response.headers.get("content-disposition")?.includes("attachment")) {
        throw new Error("Sign in and retry this download.");
      }
      const blob = await response.blob();
      const db = await openDatabase();
      const record = {
        key: `${card.dataset.userId}:${card.dataset.noteId}`,
        userId: String(card.dataset.userId),
        noteId: String(card.dataset.noteId),
        title: card.dataset.title,
        subject: card.dataset.subject,
        filename: card.dataset.filename,
        blob,
        savedAt: new Date().toISOString()
      };
      await new Promise((resolve, reject) => {
        const transaction = db.transaction(STORE, "readwrite");
        transaction.objectStore(STORE).put(record);
        transaction.oncomplete = resolve;
        transaction.onerror = transaction.onabort = () => reject(transaction.error || new Error("Save failed"));
      });
      button.textContent = "Saved offline";
    } catch (error) {
      button.textContent = error.message || "Save failed";
      setTimeout(() => { button.textContent = label; button.disabled = false; }, 2200);
      return;
    }
    button.disabled = false;
  }

  document.querySelectorAll(".offline-save").forEach((button) => {
    button.addEventListener("click", () => saveNote(button.closest("[data-note-id]"), button));
  });

  const list = document.getElementById("offline-note-list");
  if (!list) return;
  const empty = document.getElementById("offline-note-empty");
  let userId;
  try { userId = localStorage.getItem("bloom-offline-user-id"); } catch {}
  if (!userId) {
    empty.hidden = false;
    empty.textContent = "Sign in online with browser storage enabled to access your saved notes.";
    return;
  }
  openDatabase().then((db) => new Promise((resolve, reject) => {
    const request = db.transaction(STORE, "readonly").objectStore(STORE).getAll();
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  })).then((records) => {
    const visible = records.filter((record) => record.userId === userId);
    empty.hidden = visible.length > 0;
    for (const record of visible.sort((a, b) => b.savedAt.localeCompare(a.savedAt))) {
      const item = document.createElement("article");
      item.className = "offline-note-item";
      const details = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = record.title;
      const subtitle = document.createElement("p");
      subtitle.textContent = `${record.subject} · ${record.filename}`;
      const download = document.createElement("button");
      download.type = "button";
      download.className = "download-link";
      download.textContent = "Open / download";
      download.addEventListener("click", () => {
        if (window.BLOOMDevice) {
          location.href = "/notes/" + encodeURIComponent(record.noteId) + "/download";
          return;
        }
        const url = URL.createObjectURL(record.blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = record.filename;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "task-delete";
      remove.textContent = "Remove from device";
      remove.addEventListener("click", async () => {
        const database = await openDatabase();
        database.transaction(STORE, "readwrite").objectStore(STORE).delete(record.key);
        item.remove();
        if (!list.children.length) empty.hidden = false;
      });
      details.append(title, subtitle);
      item.append(details, download, remove);
      list.append(item);
    }
  }).catch(() => {
    empty.hidden = false;
    empty.textContent = "Offline storage is unavailable in this browser.";
  });
})();
