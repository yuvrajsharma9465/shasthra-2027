"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const form = byId("roll-call");
  let people = JSON.parse(byId("attendance-list").textContent);
  const limit = Number(form.dataset.limit);
  const checkpoint = form.elements.checkpoint.value;
  const search = byId("team-search"), list = byId("groups"), roster = byId("team-roster");
  const selectTeam = byId("select-team"), review = byId("review-selection");
  const save = byId("save-attendance"), clear = byId("clear-selection");
  const status = byId("desk-status"), refresh = byId("desk-refresh");
  const groups = new Map(), selected = new Set(), present = new Set();
  const index = new Map();
  let teams = [], current, rosterRevision = form.dataset.roster;
  const number = n => n.toLocaleString("en-IN");
  let open = form.dataset.open === "1", filter = "all", reviewing = false;
  let saving = false, syncing = false, generation = 0;
  let confirmedAt = new Date();
  const waiting = team => team.members.filter(p => !present.has(p.id));
  function replaceRoster(next) {
    const old = current?.id;
    people = next;
    groups.clear(); index.clear();
    for (const p of people) {
      index.set(p.id, p);
      if (p.present) present.add(p.id);
      if (!groups.has(p.team_id)) groups.set(p.team_id, {id:p.team_id,name:p.team__name||"Unassigned",room:p.room_name||"",members:[]});
      const team = groups.get(p.team_id);
      team.members.push(p);
      p.lookup = [team.name,team.room,p.name,p.registration].join(" ").toLowerCase();
    }
    for (const id of selected) if (!index.has(id)) selected.delete(id);
    teams = [...groups.values()].sort((a,b) => (a.id === null)-(b.id === null) || a.name.localeCompare(b.name,"en",{numeric:true}));
    current = groups.get(old) || teams.find(t=>waiting(t).length) || teams[0];
  }
  replaceRoster(people);
  function node(tag, cls, text) {
    const element = document.createElement(tag);
    if (cls) element.className = cls;
    if (text !== undefined) element.textContent = text;
    return element;
  }
  function announce(text, kind = "") {
    status.textContent = text;
    status.hidden = !text;
    status.className = "notice " + kind;
  }
  function teamMatches(team) {
    const query = search.value.trim().toLowerCase();
    return (filter === "all" || (filter === "waiting") === !!waiting(team).length)
      && (!query || team.members.some(p => p.lookup.includes(query)));
  }
  function renderList() {
    const matches = teams.filter(teamMatches);
    byId("group-count").textContent = number(matches.length) + " of " + number(teams.length);
    const fragment = document.createDocumentFragment();
    for (const team of matches) {
      const remaining = waiting(team);
      const chosen = remaining.filter(p => selected.has(p.id)).length;
      const row = node("button", "group-row");
      row.type = "button";
      row.dataset.team = String(team.id);
      row.setAttribute("aria-pressed", String(team === current && !reviewing));
      const icon = node("span", "group-icon", team.name.slice(0,2).toUpperCase());
      const label = node("span", "grow");
      label.append(node("strong", "", team.name),
        node("small", "", (team.room ? team.room + " · " : "") + (team.members.length - remaining.length) + "/" + team.members.length + " present"));
      const flag = chosen ? chosen + " selected" : remaining.length ? remaining.length + " waiting" : "Complete";
      row.append(icon, label, node("span", "pill " + (chosen ? "chosen" : remaining.length ? "" : "green"), flag));
      fragment.append(row);
    }
    if (!matches.length) fragment.append(node("p","empty",teams.length ? "No matches. Try another name or filter." : "No participants registered yet."));
    list.replaceChildren(fragment);
  }
  function renderRoster() {
    const members = reviewing ? [...selected].map(id => index.get(id)) : current?.members || [];
    byId("mode-label").textContent = reviewing ? "Review before saving" : "Team roster";
    byId("current-team").textContent = reviewing ? "Selected participants" : current ? current.name + (current.room ? " · " + current.room : "") : "No matching team";
    const missing = current ? waiting(current) : [];
    byId("team-count").textContent = reviewing ? "Uncheck anyone you want to leave out." :
      current ? (members.length - missing.length) + " present · " + missing.length + " waiting" : "";
    selectTeam.hidden = reviewing || !current || current.id === null || !missing.length;
    const fragment = document.createDocumentFragment();
    for (const person of members) {
      const done = present.has(person.id);
      const row = node("label","member-row" + (done ? " recorded" : ""));
      const input = node("input");
      input.type = "checkbox";
      input.value = person.id;
      input.checked = done || selected.has(person.id);
      input.disabled = done || saving || !open;
      const text = node("span","grow");
      text.append(node("strong","",person.name),node("small","",person.registration +
        (reviewing ? " · " + groups.get(person.team_id).name : "")));
      row.append(input,text,node("span","member-state"));
      fragment.append(row);
    }
    if (!members.length) fragment.append(node("p","empty",teams.length ? "Choose a team to mark attendance." : "Ask the admin to add participants first."));
    roster.replaceChildren(fragment);
  }
  function controls() {
    const n = selected.size;
    if (n && status.classList.contains("success")) announce("");
    const count = new Set([...selected].map(id => index.get(id).team_id)).size;
    byId("selected-count").textContent = n ? n + " selected across " + count + (count === 1 ? " group" : " groups") : "Select members to mark present";
    review.textContent = reviewing ? "Back to team" : n ? "Review selection" : "No selection";
    review.disabled = !n || saving;
    save.disabled = saving || !open || !n;
    save.querySelector("span").textContent = saving ? "Saving…" : !open ? "Check-in closed" : n ? "Mark " + n + " present" : "Mark present";
    clear.disabled = saving || !n;
    selectTeam.disabled = saving || !open;
    refresh.disabled = saving || syncing;
    selectTeam.textContent = current && waiting(current).every(p => selected.has(p.id)) ? "Deselect team" : "Select all waiting";
    for (const input of roster.querySelectorAll("input")) {
      const id = Number(input.value), done = present.has(id), chosen = selected.has(id);
      input.disabled = done || saving || !open;
      input.checked = done || chosen;
      input.closest("label").querySelector(".member-state").textContent = done ? "Present" : chosen ? "Selected" : "Waiting";
    }
  }
  function render() {
    if (!selected.size) reviewing = false;
    if (!current || !teamMatches(current)) current = teams.find(teamMatches);
    const pct = people.length ? Math.round(1000 * present.size / people.length) / 10 : 0;
    byId("event-count").textContent = number(present.size) + " / " + number(people.length);
    byId("pending-count").textContent = number(people.length - present.size) + " waiting";
    byId("desk-percent").textContent = pct + "%";
    byId("desk-progress").value = pct;
    renderList();
    renderRoster();
    controls();
  }
  function changedFilter() {
    reviewing = false;
    render();
    list.scrollTop = 0;
    roster.scrollTop = 0;
  }
  search.addEventListener("input", changedFilter);
  search.addEventListener("keydown", e => {
    if (e.key === "Enter") {
      e.preventDefault();
      list.querySelector(".group-row")?.click();
    }
  });
  form.querySelectorAll("[data-show]").forEach(btn => btn.addEventListener("click", () => {
    filter = btn.dataset.show;
    form.querySelectorAll("[data-show]").forEach(item => item.setAttribute("aria-pressed",String(item === btn)));
    changedFilter();
  }));
  list.addEventListener("click", e => {
    const row = e.target.closest("[data-team]");
    if (!row) return;
    current = groups.get(row.dataset.team === "null" ? null : Number(row.dataset.team));
    reviewing = false;
    render();
    roster.scrollTop = 0;
    list.querySelector('[aria-pressed="true"]')?.focus({preventScroll:true});
    if (matchMedia("(max-width: 780px)").matches) byId("current-team").closest("section").scrollIntoView({block:"start"});
  });
  function atLimit() {
    announce("Up to " + limit + " participants per save. Confirm this selection first.", "error");
  }
  roster.addEventListener("change", e => {
    const input = e.target, id = Number(input.value);
    if (saving || present.has(id) || !open) return;
    if (!input.checked) selected.delete(id);
    else if (selected.size < limit) selected.add(id);
    else atLimit();
    if (reviewing) render();
    else { renderList(); controls(); }
  });
  selectTeam.addEventListener("click", () => {
    if (!current || !open || saving || current.id === null) return;
    const ids = waiting(current).map(p => p.id);
    if (ids.every(id => selected.has(id))) ids.forEach(id => selected.delete(id));
    else if (new Set([...selected,...ids]).size > limit) return atLimit();
    else ids.forEach(id => selected.add(id));
    renderList(); controls();
  });
  review.addEventListener("click", () => { reviewing = !reviewing; render(); roster.scrollTop = 0; });
  clear.addEventListener("click", () => { selected.clear(); render(); });
  window.addEventListener("beforeunload", e => {
    if (selected.size) { e.preventDefault(); e.returnValue = ""; }
  });

  function updated() {
    confirmedAt = new Date();
    byId("desk-updated").textContent = "Synced " + confirmedAt.toLocaleTimeString("en-GB",{hour:"2-digit",minute:"2-digit",second:"2-digit"});
  }
  async function server(url, options) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(),12000);
    try {
      const response = await fetch(url,{...options,redirect:"error",cache:"no-store",signal:controller.signal});
      if (response.status === 403) throw new Error("Your session changed. Sign in again and verify attendance.");
      if (!response.headers.get("content-type")?.includes("application/json")) throw new Error();
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Request failed. Please retry.");
      return data;
    } finally {
      clearTimeout(timer);
    }
  }
  let failures = 0, timer;
  async function sync() {
    if (saving || syncing || document.hidden) return;
    const ticket = generation;
    syncing = true;
    refresh.disabled = true;
    try {
      const data = await server(form.action + "?status=1&roster=" + encodeURIComponent(rosterRevision||""));
      if (ticket !== generation) return;
      if (String(data.checkpoint) !== checkpoint) {
        open = false; controls();
        return announce("The checkpoint changed. Reload the roster before continuing.","error");
      }
      const changedRoster = !!data.people;
      if (changedRoster) {
        const before = selected.size;
        replaceRoster(data.people);
        rosterRevision = data.roster_revision;
        if (before > selected.size) announce("Some selections were removed from the roster. Review before saving.","error");
      }
      const arrived = new Set(data.present.filter(id => index.has(id)));
      const changed = present.size !== arrived.size || [...arrived].some(id => !present.has(id));
      const gateChanged = open !== data.open;
      open = data.open;
      failures = 0; updated();
      if (changed || gateChanged || changedRoster) {
        const before = selected.size;
        present.clear();
        arrived.forEach(id => { present.add(id); selected.delete(id); });
        if (before > selected.size) announce((before - selected.size) + " selected already checked in. The selection has been updated.");
        if (gateChanged) {
          const pill = document.querySelector("header .pill");
          pill.classList.toggle("green", open);
          pill.replaceChildren(node("i"),open ? "Check-in open" : "Check-in closed");
          announce(open ? "Check-in is open." : "Check-in has closed.");
        }
        render();
      }
    } catch {
      failures++;
      if (ticket === generation) byId("desk-updated").textContent = "Sync paused · Retry";
    } finally { syncing = false; refresh.disabled = saving; }
  }
  form.addEventListener("submit", async e => {
    e.preventDefault();
    if (!selected.size || saving || !open) return;
    const payload = new FormData(form);
    selected.forEach(id => payload.append("participant",id));
    generation++;
    saving = true;
    controls();
    announce("Confirming attendance…");
    try {
      const data = await server(form.action, {method:"POST",body:payload});
      [...data.added,...data.existing].forEach(id => { selected.delete(id); present.add(id); });
      reviewing = false;
      announce(data.added.length + " marked present" + (data.existing.length ? " · " + data.existing.length + " already present" : "") + ".", "success");
      render();
    } catch (error) {
      const message = error.name === "Error" && error.message ? error.message : "Save unconfirmed. Keep this tab open, refresh attendance and retry. Use the paper roster if needed.";
      announce(message,"error");
    } finally { saving = false; controls(); }
  });
  refresh.addEventListener("click",sync);
  document.addEventListener("visibilitychange",sync);
  window.addEventListener("online",sync);
  window.addEventListener("offline",() => { byId("desk-updated").textContent = "Offline · Retry"; });
  async function tick() {
    await sync();
    timer = setTimeout(tick,Math.min(90000,10000*2**Math.min(failures,3))*(0.85+Math.random()*0.3));
  }
  timer = setTimeout(tick,10000);
  render(); updated();
})();
