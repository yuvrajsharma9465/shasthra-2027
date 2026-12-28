"use strict";
const el = (id) => document.getElementById(id);
function menu(open) {
  document.body.classList.toggle("menu-open", open);
  el("open")?.setAttribute("aria-expanded", String(open));
  el(open ? "close" : "open")?.focus();
}
el("open")?.addEventListener("click", () => menu(true));
for (const id of ["scrim", "close"])
  el(id)?.addEventListener("click", () => menu(false));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && document.body.classList.contains("menu-open"))
    menu(false);
});
el("print")?.addEventListener("click", () => window.print());
if (el("rubric")) {
  const rubric = el("rubric");
  function update() {
    const total = [...rubric.querySelectorAll('input[type="number"]')].reduce(
      (n, f) => n + (+f.value || 0),
      0,
    );
    el("total").value = total + " / 30";
  }
  rubric.addEventListener("input", update);
  rubric.addEventListener("submit", (e) => {
    if (
      e.submitter?.value === "submit" &&
      !confirm("Submit final scores? You cannot edit them afterwards.")
    )
      e.preventDefault();
  });
  update();
}

function drawOn(canvas, draw) {
  function render() {
    const w = canvas.clientWidth,
      h = canvas.clientHeight;
    if (!w || !h) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const width = Math.round(w * dpr), height = Math.round(h * dpr);
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, width, height);
    ctx.save();
    ctx.scale(dpr, dpr);
    draw(ctx, w, h);
    ctx.restore();
  }
  new ResizeObserver(render).observe(canvas);
  document.fonts.ready.then(render);
  return render;
}

// Keep both bands centred on the emblem when the poster changes aspect ratio.
if (el("ribbon")) {
  const canvas = el("ribbon");
  const emblem = document.querySelector(".emblem");
  const paint = drawOn(canvas, (ctx, w, h) => {
    const bounds = emblem.getBoundingClientRect();
    const center = bounds.top - canvas.getBoundingClientRect().top + bounds.height / 2;
    const span = Math.min(w, h * 0.87);
    for (const side of [-1, 1]) {
      const ink = ctx.createLinearGradient(0, 0, w, 0);
      ink.addColorStop(0, side === 1 ? "#62cbff" : "#b295ff");
      ink.addColorStop(1, side === 1 ? "#a595f9" : "#4db6df");
      ctx.strokeStyle = ink;
      ctx.lineWidth = 1;
      for (let i = 0; i <= 58; i++) {
        const f = i / 58;
        ctx.globalAlpha = 0.15 + 0.55 * Math.sin(f * Math.PI);
        ctx.beginPath();
        ctx.moveTo(-0.1*w, center + side * span * (.24 - .45*f));
        ctx.bezierCurveTo(
          w*.21, center - side * span * (.56 - .92*f),
          w*.72, center + side * span * (.58 - .76*f),
          w*1.1, center - side * span * (.38 - .54*f)
        );
        ctx.stroke();
      }
    }
  });
  new ResizeObserver(paint).observe(emblem);
}
