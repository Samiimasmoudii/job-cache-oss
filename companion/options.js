"use strict";
const $ = (id) => document.getElementById(id);
const status = (text, cls) => { $("status").textContent = text; $("status").className = cls || ""; };

chrome.storage.local.get({ baseUrl: "http://localhost:8000", token: "" }).then((s) => {
  $("baseUrl").value = s.baseUrl;
  $("token").value = s.token;
});

$("save").onclick = async () => {
  const baseUrl = $("baseUrl").value.trim().replace(/\/+$/, "") || "http://localhost:8000";
  if (!/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(baseUrl)) {
    status("The dashboard address must be on this computer, e.g. http://localhost:8000", "bad");
    return;
  }
  await chrome.storage.local.set({ baseUrl, token: $("token").value.trim() });
  status("Saved.", "ok");
};

$("test").onclick = async () => {
  await $("save").onclick();
  if ($("status").className === "bad") return;
  status("Checking…");
  const res = await chrome.runtime.sendMessage({ type: "testConnection" });
  if (res && res.ok) status("Connected to job cache.", "ok");
  else status(`Not connected: ${(res && res.error) || "no answer"}. Is ./run.sh running, and is the token current?`, "bad");
};
