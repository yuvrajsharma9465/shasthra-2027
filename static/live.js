"use strict";
(() => {
  const shell = document.querySelector("[data-live-url]");
  if (!shell) return;
  const indicator = document.getElementById("live-indicator");
  const banner = document.getElementById("live-update");
  const announcement = document.getElementById("live-announcement");
  let initial = JSON.parse(document.getElementById("live-initial").textContent || "{}") || {};
  let baseline = initial.revision, etag = baseline ? '"' + baseline + '"' : "", interval = initial.interval || 20;
  let timer, running = false, failures = 0, pending = false, dirty = false;
  const roll = !!document.getElementById("roll-call");
  // Never overwrite data entry or selected attendance. The desk has its own sync.
  document.querySelector(".content").addEventListener("input", e => {
    if (e.target.closest("form[method='post'],form[method='POST']")) dirty = true;
  });
  function state(text, kind) {
    indicator.textContent = text;
    indicator.dataset.state = kind;
  }
  function refresh() {
    if (dirty || roll) {
      if (!window.confirm("Reload and discard any unsaved changes?")) return;
    }
    location.reload();
  }
  document.getElementById("live-reload").addEventListener("click", refresh);
  function safeToRefresh() {
    return shell.dataset.liveAuto === "yes" && !dirty && !roll &&
      !document.querySelector("dialog[open]") &&
      !document.activeElement?.matches("input,textarea,select,[contenteditable],button,a") &&
      !window.getSelection()?.toString();
  }
  function schedule() {
    clearTimeout(timer);
    if (!document.hidden) timer = setTimeout(poll, Math.min(90000, interval*1000*Math.pow(2,Math.min(failures,3))) * (0.85+Math.random()*0.3));
  }
  async function poll() {
    if (running || document.hidden) return;
    running = true;
    const controller = new AbortController(), timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(shell.dataset.liveUrl, {
        headers: {Accept:"application/json", ...(etag ? {"If-None-Match":etag} : {})},
        cache:"no-store", redirect:"manual", signal:controller.signal,
      });
      if (response.status !== 304) {
        if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) throw new Error();
        const data = await response.json();
        interval = data.interval || interval;
        announcement.textContent = data.announcement || "";
        announcement.hidden = !data.announcement;
        const gate = document.querySelector("header .pill");
        if (gate) {
          gate.classList.toggle("green", data.open);
          gate.replaceChildren(document.createElement("i"), data.open ? "Check-in open" : "Check-in closed");
        }
        if (baseline && baseline !== data.revision) pending = true;
        baseline = data.revision;
        etag = response.headers.get("ETag") || "";
      }
      failures = 0;
      state("Live", "live");
      if (pending && !roll) {
        banner.hidden = false;
        if (safeToRefresh()) {
          // Restore scroll after a data-driven reload, never store credentials.
          try {sessionStorage.setItem("s27-scroll", JSON.stringify([location.pathname+location.search,scrollY]));} catch {}
          location.reload();
          return;
        }
      }
    } catch {
      failures++;
      state(navigator.onLine ? "Sync paused" : "Offline", "offline");
    } finally {
      clearTimeout(timeout); running = false; schedule();
    }
  }
  try {
    const saved = JSON.parse(sessionStorage.getItem("s27-scroll"));
    sessionStorage.removeItem("s27-scroll");
    if (saved?.[0] === location.pathname+location.search) requestAnimationFrame(() => scrollTo(0,saved[1]));
  } catch {}
  document.addEventListener("visibilitychange", () => { if (document.hidden) clearTimeout(timer); else poll(); });
  window.addEventListener("online", poll);
  window.addEventListener("offline", () => state("Offline","offline"));
  schedule();
})();
