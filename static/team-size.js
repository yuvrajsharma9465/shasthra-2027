(() => {
  const picker = document.querySelector(".size-picker");
  if (!picker) return;
  const form = picker.closest("form");
  const select = picker.querySelector("select");
  const custom = picker.querySelector("input");
  const hint = picker.querySelector("[role=status]");
  const field = form.querySelector(".field-members");
  const names = field.querySelector("textarea");
  const saved = names.value.split(/\r?\n/);
  const rows = [];
  const list = document.createElement("div");
  list.className = "teammate-list";
  field.prepend(list);

  function render() {
    const more = select.value === "more";
    custom.hidden = custom.disabled = !more;
    select.name = more ? "" : "team_size";
    custom.name = more ? "team_size" : "";
    const count = more ? (custom.validity.valid ? custom.valueAsNumber : 0) : Number(select.value);
    const extra = Math.max(0, count - 1);
    while (rows.length < extra) {
      const i = rows.length;
      const label = document.createElement("label");
      label.textContent = "Member " + (i + 2) + " · Full name";
      const input = document.createElement("input");
      input.type = "text";
      input.autocomplete = "off";
      input.maxLength = 90;
      input.required = true;
      input.pattern = ".*\\S.*";
      input.placeholder = "Enter teammate’s full name";
      input.id = "teammate-" + (i + 2);
      input.value = saved[i] || "";
      label.htmlFor = input.id;
      label.append(input);
      list.append(label);
      rows.push(input);
    }
    rows.forEach((input, i) => {
      input.disabled = input.parentElement.hidden = i >= extra;
    });
    field.hidden = !extra && !field.querySelector(".errorlist");
    hint.textContent = !count ? "You are member 1. Choose a size to add your teammates."
      : count === 1 ? "Only your name is needed."
      : "You are member 1. Add " + extra + (extra === 1 ? " teammate below." : " teammates below.");
  }

  const initial = Number(picker.dataset.count || (names.value ? saved.length + 1 : 0));
  select.value = initial > 10 ? "more" : String(initial || "");
  if (initial > 10) custom.value = initial;
  select.disabled = false;
  render();
  picker.hidden = false;
  field.querySelector("label[for=id_members]").hidden = true;
  names.hidden = true;
  form.querySelector("label[for=id_captain]").textContent = "Member 1 · Team lead’s full name";
  select.addEventListener("change", render);
  custom.addEventListener("input", render);
  window.addEventListener("pageshow", render);
  form.addEventListener("submit", () => {
    names.value = rows.filter(input => !input.disabled).map(input => input.value.trim()).join("\n");
  });
})();
