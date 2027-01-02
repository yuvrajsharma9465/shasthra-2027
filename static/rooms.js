"use strict";
(() => {
  const root = document.querySelector("[data-directory],[data-editor]");
  if (!root) return;
  const search = root.querySelector('input[type="search"]');
  const filter = root.querySelector("select");
  const tabs = [...root.querySelectorAll("[data-list]")];
  const panes = [...root.querySelectorAll("[data-view]")];
  const rows = new Map(panes.map(pane => [pane,
    [...pane.querySelectorAll("[data-entry]")].map(row => ({
      row, input: row.querySelector("input"), text: row.textContent.toLowerCase()
    }))
  ]));
  let active = panes[0];
  function refresh() {
    const term = search.value.trim().toLowerCase();
    const entries = rows.get(active);
    let visible = 0;
    for (const {row, input, text} of entries) {
      const matches = !filter || filter.value === "all" ||
        (filter.value === "here" ? input.checked : !input.checked && !row.hasAttribute("data-elsewhere"));
      row.hidden = !matches || !text.includes(term);
      if (!row.hidden) {
        visible++;
        for (const tag of row.querySelectorAll(".room-tag")) {
          tag.classList.toggle("matched", Boolean(term) && tag.textContent.toLowerCase().includes(term));
        }
      }
    }
    root.querySelector("[data-no-result]").hidden = visible > 0 || entries.length === 0;
  }
  function select(key) {
    for (const tab of tabs) tab.setAttribute("aria-pressed", String(tab.dataset.list === key));
    for (const pane of panes) {
      pane.hidden = pane.dataset.view !== key;
      if (!pane.hidden) active = pane;
    }
    if (filter) {
      filter.value = "all";
      search.placeholder = key === "teams" ? "Search by team or track" : "Search " + key;
    }
    search.value = "";
    refresh();
  }
  for (const tab of tabs) tab.addEventListener("click", () => select(tab.dataset.list));
  search.addEventListener("input", refresh);
  search.addEventListener("keydown", event => { if (event.key === "Enter") event.preventDefault(); });
  filter?.addEventListener("change", refresh);
  if (root.hasAttribute("data-editor")) {
    // A full room can exceed the portal's 400 POST field limit. Keep the global limit.
    root.addEventListener("formdata", ({formData}) => {
      for (const {dataset} of panes) {
        const values = formData.getAll(dataset.view);
        formData.delete(dataset.view);
        if (values.length) formData.set(dataset.view, values.join(","));
      }
    });
    const move = root.querySelector("[data-move]");
    const confirm = move.querySelector("input");
    function counts() {
      for (const pane of panes) {
        const count = rows.get(pane).filter(item => item.input.checked).length;
        for (const el of root.querySelectorAll('[data-count="' + pane.dataset.view + '"]'))
          el.textContent = count;
      }
      const remove = document.querySelector(".room-remove");
      if (remove) remove.hidden = !!root.querySelector("[data-entry] input:checked");
      const transfers = [...root.querySelectorAll("[data-transfer] input:checked")];
      move.hidden = !transfers.length;
      confirm.required = !move.hidden;
      move.querySelector("p").textContent = transfers.length > 5
        ? "Moving " + transfers.length + " teams or coordinators."
        : "Moving " + transfers.map(el =>
        el.closest("label").querySelector("strong").textContent).join(", ") + ".";
    }
    root.addEventListener("change", e => {
      if (!e.target.closest("[data-entry]")) return;
      if (e.target.closest("[data-transfer]")) confirm.checked = false;
      counts();
      refresh();
    });
    root.querySelector("[data-totals]").hidden = false;
    window.addEventListener("pageshow", counts);
    counts();
  }
  root.querySelectorAll("[data-tools]").forEach(el => { el.hidden = false; });
  select(location.hash === "#waiting" && root.querySelector('[data-view="waiting"]')
    ? "waiting" : active.dataset.view);
})();
