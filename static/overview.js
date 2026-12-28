"use strict";

(() => {
  const form = el("quick-search");
  const input = el("quick-query");
  const list = el("quick-list");
  const all = (selector) => Array.from(document.querySelectorAll(selector));

  function choices(key, onChange) {
    const buttons = all("[data-" + key + "]");
    for (const button of buttons) {
      button.addEventListener("click", () => {
        for (const item of buttons) item.setAttribute("aria-pressed", String(item === button));
        onChange(button.dataset[key]);
      });
    }
  }

  document.querySelector("[data-refresh]")?.addEventListener("click", () => location.reload());
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k" &&
        !document.body.classList.contains("menu-open")) {
      event.preventDefault();
      input.focus();
      input.select();
    }
  });

  // Keep normal GET search available even if suggestions are slow or unavailable.
  if (list) {
    const status = el("search-status");
    let timer, request;
    function close() {
      clearTimeout(timer);
      request?.abort();
      list.hidden = true;
      status.textContent = "";
    }
    function link(query, label) {
      const a = document.createElement("a");
      a.href = form.action + "?" + new URLSearchParams({ q: query });
      a.textContent = label;
      list.append(a);
      return a;
    }
    async function suggest(query) {
      request = new AbortController();
      const { signal } = request;
      const params = new URLSearchParams({ q: query, suggest: "1" });
      try {
        const response = await fetch(form.action + "?" + params, { signal, redirect: "error" });
        if (!response.ok) throw new Error("Search unavailable");
        const { matches } = await response.json();
        if (signal.aborted) return;
        list.replaceChildren();
        for (const match of matches) {
          const item = link(match.id, match.name);
          const detail = document.createElement("small");
          detail.textContent = [match.id, match.team, match.present ? "Checked in" : "Waiting"].join(" · ");
          item.append(detail);
        }
        const summary = matches.length ? "View all results" : "No matching participants";
        if (matches.length) link(query, summary);
        else list.textContent = summary;
        status.textContent = matches.length ? matches.length + " suggestions available" : summary;
      } catch {
        if (signal.aborted) return;
        list.replaceChildren();
        link(query, "Search the full participant list");
      }
      list.hidden = false;
    }
    function queue() {
      close();
      const query = input.value.trim();
      if (query) timer = setTimeout(() => suggest(query), 180);
    }
    input.addEventListener("input", queue);
    input.addEventListener("focus", () => { if (list.hidden) queue(); });
    form.addEventListener("focusout", (event) => {
      if (!form.contains(event.relatedTarget)) close();
    });
    form.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !list.hidden) {
        event.preventDefault();
        input.focus();
        close();
      } else if (!list.hidden && ["ArrowDown", "ArrowUp"].includes(event.key)) {
        const items = [input, ...list.querySelectorAll("a")];
        const next = items.indexOf(event.target) + (event.key === "ArrowDown" ? 1 : -1);
        event.preventDefault();
        items[(next + items.length) % items.length].focus();
      }
    });
  }

  if (el("work-list")) {
    const jobs = all("[data-job]");
    const empty = el("work-empty");
    let selection = "all";
    function filter() {
      const query = input.value.trim().toLowerCase();
      let count = 0;
      for (const job of jobs) {
        const state = job.dataset.job;
        const allowed = selection === "all" || state === selection ||
          (selection === "pending" && state === "draft") ||
          (selection === "notes" && +job.dataset.notes > 0);
        const matches = Array.from(job.cells).slice(0, 3)
          .some((cell) => cell.textContent.toLowerCase().includes(query));
        job.hidden = !(allowed && matches);
        if (!job.hidden) count++;
      }
      empty.hidden = count !== 0;
      empty.cells[0].textContent = jobs.length ? "No teams match this search and filter." : "No teams assigned yet.";
      const label = selection === "notes" ? " · Most notes first" : "";
      el("work-summary").textContent = count + (count === 1 ? " team" : " teams") + label + " ·";
    }
    choices("work", (value) => {
      selection = value;
      const ordered = value === "notes" ? [...jobs].sort((a, b) => b.dataset.notes - a.dataset.notes) : jobs;
      empty.before(...ordered);
      filter();
    });
    input.addEventListener("input", filter);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      filter();
      el("work-list").querySelector("tr:not([hidden]) a")?.focus();
    });
    filter();
  }

  if (!el("chart")) return;
  choices("method", (method) => {
    let count = 0;
    for (const row of all("[data-visit]")) {
      row.hidden = count >= 6 || (method !== "all" && method !== row.dataset.visit);
      if (!row.hidden) count++;
    }
    const empty = el("no-visits");
    empty.hidden = count > 0;
    empty.cells[0].textContent = method === "all" ? "No check-ins yet." :
      "No " + (method === "qr" ? "QR" : "manual") + " check-ins yet.";
  });

  const data = JSON.parse(el("chart-data").textContent);
  const canvas = el("chart"), tip = el("tooltip");
  let range = 8, series = data.slice(-range), style = "line", active = -1;
  let firstX = 0, step = 1;
  const format = (n) => n.toLocaleString("en-IN") + (n === 1 ? " check-in" : " check-ins");

  function updateValue() {
    const index = active >= 0 ? active : series.length - 1;
    const point = series[index];
    canvas.setAttribute("aria-valuenow", String(index + 1));
    canvas.setAttribute("aria-valuetext", point.label + " IST, " + format(point.count));
  }
  function updateRange(value) {
    range = Number(value);
    series = data.slice(-range);
    active = -1;
    const total = series.reduce((sum, item) => sum + item.count, 0);
    el("chart-summary").textContent = format(total) + " · " + series[0].label + " to now (IST)";
    canvas.setAttribute("aria-valuemax", String(series.length));
    updateValue();
    render();
  }

  const render = drawOn(canvas, (ctx, w, h) => {
    const bars = style === "bars";
    const left = 39, right = w - 23, top = 16, bottom = h - 30;
    step = (right - left) / (series.length - (bars ? 0 : 1));
    firstX = left + (bars ? step / 2 : 0);
    const peak = Math.max(...series.map((d) => d.count));
    const unit = peak > 400 ? 50 : peak > 40 ? 5 : 1;
    const tick = Math.max(1, Math.ceil(peak / (4 * unit))) * unit;
    const x = (i) => firstX + step * i;
    const y = (n) => bottom - ((bottom - top) * n) / (tick * 4);

    ctx.font = "11px Inter, sans-serif";
    ctx.textBaseline = "middle";
    ctx.textAlign = "right";
    ctx.fillStyle = "#9caecc";
    ctx.strokeStyle = "#323646";
    ctx.setLineDash([4, 4]);
    for (let i = 0; i <= 4; i++) {
      const count = i * tick;
      ctx.fillText(String(count), left - 10, y(count));
      ctx.beginPath();
      ctx.moveTo(left, y(count));
      ctx.lineTo(right, y(count));
      ctx.stroke();
    }
    ctx.setLineDash([]);
    ctx.textAlign = "center";
    const labels = Math.min(series.length, Math.max(2, 1 + Math.floor((x(series.length - 1) - x(0)) / 57)));
    for (let i = 0; i < labels; i++) {
      const index = Math.round(i * (series.length - 1) / (labels - 1));
      ctx.fillText(series[index].label, x(index), h - 10);
    }
    if (active >= 0) {
      ctx.strokeStyle = "#ad9bfc";
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(x(active), top);
      ctx.lineTo(x(active), bottom);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    if (bars) {
      const width = Math.min(44, step * 0.63);
      const ink = ctx.createLinearGradient(0, top, 0, bottom);
      ink.addColorStop(0, "#a589ff");
      ink.addColorStop(1, "#48ccb7");
      series.forEach((d, i) => {
        const height = bottom - y(d.count);
        if (!height) return;
        const radius = Math.min(6, width / 2, height / 2);
        const start = x(i) - width / 2, end = start + width;
        ctx.fillStyle = active === i ? "#d3b4ff" : ink;
        ctx.beginPath();
        ctx.moveTo(start, bottom);
        ctx.arcTo(start, y(d.count), end, y(d.count), radius);
        ctx.arcTo(end, y(d.count), end, bottom, radius);
        ctx.lineTo(end, bottom);
        ctx.fill();
      });
    } else {
      const area = new Path2D();
      area.moveTo(x(0), y(series[0].count));
      for (let i = 1; i < series.length; i++) {
        const mid = x(i) - step / 2;
        area.bezierCurveTo(mid, y(series[i - 1].count), mid, y(series[i].count), x(i), y(series[i].count));
      }
      ctx.lineWidth = 2.8;
      ctx.strokeStyle = "#62e1bf";
      ctx.stroke(area);
      area.lineTo(right, bottom);
      area.lineTo(left, bottom);
      area.closePath();
      const wash = ctx.createLinearGradient(0, top, 0, bottom);
      wash.addColorStop(0, "#4dd8b752");
      wash.addColorStop(1, "#639fba03");
      ctx.fillStyle = wash;
      ctx.fill(area);
      series.forEach((d, i) => {
        if (range === 24 && active !== i && step < 19) return;
        ctx.beginPath();
        ctx.arc(x(i), y(d.count), active === i ? 5.5 : 3.8, 0, Math.PI * 2);
        ctx.fillStyle = active === i ? "#d3b4ff" : "#62e1bf";
        ctx.fill();
        ctx.lineWidth = 1.8;
        ctx.strokeStyle = "#151d36";
        ctx.stroke();
      });
    }
    tip.hidden = active < 0;
    if (active >= 0) {
      const point = series[active];
      tip.textContent = point.label + " · " + format(point.count);
      const edge = tip.offsetWidth / 2 + 3;
      tip.style.left = Math.min(w - edge, Math.max(edge, x(active))) + "px";
      tip.style.top = Math.max(30, y(point.count) - 9) + "px";
    }
  });
  choices("hours", updateRange);
  choices("style", (value) => { style = value; render(); });
  function highlight(index) {
    if (index === active) return;
    active = index;
    updateValue();
    render();
  }
  function inspect(event) {
    const local = event.clientX - canvas.getBoundingClientRect().left;
    const index = Math.round((local - firstX) / step);
    highlight(Math.max(0, Math.min(series.length - 1, index)));
  }
  canvas.addEventListener("pointermove", inspect);
  canvas.addEventListener("pointerdown", inspect);
  canvas.addEventListener("pointerleave", (event) => {
    if (event.pointerType !== "touch") highlight(-1);
  });
  canvas.addEventListener("focus", () => { if (active < 0) highlight(series.length - 1); });
  canvas.addEventListener("blur", () => highlight(-1));
  canvas.addEventListener("keydown", (event) => {
    const last = series.length - 1, current = active < 0 ? last : active;
    const keys = {
      ArrowLeft: Math.max(0, current - 1), ArrowRight: Math.min(last, current + 1),
      ArrowDown: Math.max(0, current - 1), ArrowUp: Math.min(last, current + 1),
      Home: 0, End: last, Escape: -1,
    };
    if (Object.hasOwn(keys, event.key)) {
      event.preventDefault();
      highlight(keys[event.key]);
    }
  });
  updateRange(range);
})();
