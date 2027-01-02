"use strict";
(() => {
  document.querySelectorAll(".scroll table").forEach((table) => {
    if (table.closest(".bottom")) return;
    const labels = [...table.querySelectorAll("thead th")].map((cell) => cell.textContent);
    if (!labels.length) return;
    for (const row of table.tBodies[0].rows) {
      for (const cell of row.cells) cell.dataset.label = labels[cell.cellIndex];
    }
    table.classList.add("compact-list");
  });
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });
  document.querySelector("[data-copy]")?.addEventListener("click", async (event) => {
    const secret = document.getElementById("secret");
    try {
      await navigator.clipboard.writeText(secret.textContent);
      event.target.textContent = "Copied";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(secret);
      window.getSelection().removeAllRanges();
      window.getSelection().addRange(range);
      event.target.textContent = "Password selected";
    }
  });
  document.querySelectorAll("input[type=password]").forEach((field) => {
    const wrap = document.createElement("span");
    wrap.className = "password-wrap";
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Show";
    button.setAttribute("aria-pressed", "false");
    field.before(wrap);
    wrap.append(field, button);
    button.addEventListener("click", () => {
      const visible = field.type === "text";
      field.type = visible ? "password" : "text";
      button.textContent = visible ? "Show" : "Hide";
      button.setAttribute("aria-pressed", String(!visible));
    });
  });

  const ribbon = document.querySelector(".waves");
  if (ribbon) {
    const style = getComputedStyle(ribbon);
    drawOn(ribbon, (ctx, w, h) => {
      const color = ctx.createLinearGradient(0, 0, w, 0);
      color.addColorStop(0, "transparent");
      color.addColorStop(.4, style.getPropertyValue("--pop").trim());
      color.addColorStop(.74, style.getPropertyValue("--pop2").trim());
      color.addColorStop(1, "transparent");
      ctx.strokeStyle = color;
      for (let i = 0; i < 60; i++) {
        const t = i / 60;
        ctx.globalAlpha = Math.sin(t * Math.PI) * .48;
        ctx.lineWidth = .8;
        ctx.beginPath();
        ctx.moveTo(0, h * (.54 + t * .45));
        ctx.bezierCurveTo(w * .33, h * (-.42 + 2 * t), w * .42, h * (2.36 - 2.4 * t), w * .69, h * (.25 + .39 * t));
        ctx.bezierCurveTo(w * .86, h * (-.61 + t * 2.2), w * .94, h * (.4 - t * .4), w, h * (.47 + t * .54));
        ctx.stroke();
      }
    });
  }

  const deleteForm = document.querySelector("form[data-delete-team]");
  if (deleteForm) {
    const expected = document.getElementById("expected-team").textContent;
    const input = deleteForm.elements.team_name;
    const button = deleteForm.querySelector("button[type=submit]");
    function checkName() { button.disabled = input.value !== expected; }
    input.addEventListener("input", checkName);
    window.addEventListener("pageshow", checkName);
    checkName();
  }

  const globe = document.getElementById("globe");
  if (!globe) return;
  // Tilt a luminous point grid in 3D and project it into a pair of orbital rings.
  const tau = Math.PI * 2;
  let rotation = .3, tilt = -.28, nextTilt = -.28;
  const compact = !!globe.closest(".hero-head");
  const bands = Array.from({length: 7}, () => []);
  const rows = compact ? 23 : 34;
  for (let row = -rows; row <= rows; row++) {
    const lat = row / (rows + 1) * Math.PI / 2;
    const n = Math.ceil(rows * 4.25 * Math.cos(lat));
    for (let i = 0; i < n; i++) {
      const a = Math.sin(lat), lng = i * tau / n;
      const wave = .5 + .5 * Math.sin(11 * a + 5 * Math.cos(3 * lng + a) + Math.sin(lng));
      bands[Math.round(wave * 6)].push([
        a, Math.cos(lat) * Math.sin(lng), Math.cos(lat) * Math.cos(lng)
      ]);
    }
  }
  const paint = drawOn(globe, (c, w, h) => {
    const r = Math.min(w * .31, h * .383);
    const cx = w * .5, cy = h * .51;
    c.translate(cx, cy);
    const halo = c.createRadialGradient(0, 0, r * .75, 0, 0, r * 1.27);
    halo.addColorStop(0, "#1cbba744");
    halo.addColorStop(.28, "#a775f932");
    halo.addColorStop(1, "#3731da00");
    c.fillStyle = halo;
    c.fillRect(-cx, -cy, w, h);
    for (let i = 0; i < 190; i++) {
      const x = Math.sin(i * 71.631) * w * .475, y = Math.cos(i * 92.4) * h * .47;
      const size = i % 8 === 0 ? 2 : 1;
      c.fillStyle = i % 4 ? "#b3beff55" : "#9cf5ff99";
      c.fillRect(x, y, size, size);
    }
    c.rotate(-.27);
    const orbit = (n, front) => {
      c.save();
      c.rotate(n === 1 ? -.08 : .75);
      c.beginPath();
      const width = r * (n === 1 ? 1.62 : 1.28);
      const height = r * (n === 1 ? .36 : .68);
      c.ellipse(0, 0, width, height, 0, front ? 0 : Math.PI, front ? Math.PI : tau);
      c.strokeStyle = n === 1 ? "#74edd6ad" : "#fdba897a";
      c.lineWidth = n === 1 ? 1.15 : .8;
      c.stroke();
      const angle = (n === 1 ? 2.72 : .81) + rotation * (n === 1 ? .9 : -.65);
      if (front === (Math.sin(angle) >= 0)) {
        c.beginPath();
        c.shadowColor = n === 1 ? "#36e9bf" : "#ffa06b";
        c.shadowBlur = 15;
        c.arc(width * Math.cos(angle), height * Math.sin(angle), (n === 1 ? 4.5 : 3) * (compact ? .66 : 1), 0, tau);
        c.fillStyle = "#f3f6ff";
        c.fill();
      }
      c.restore();
    };
    orbit(1, false); orbit(2, false);
    const sphere = c.createRadialGradient(-r * .38, -r * .68, 1, 0, 0, r);
    sphere.addColorStop(0, "#167777");
    sphere.addColorStop(.44, "#112439");
    sphere.addColorStop(.88, "#231939");
    sphere.addColorStop(1, "#8356cd");
    c.fillStyle = sphere;
    c.beginPath(); c.arc(0, 0, r, 0, tau); c.fill();
    c.strokeStyle = "#bfb5ffdc"; c.stroke();
    const yCos = Math.cos(tilt), ySin = Math.sin(tilt);
    const spectrum = c.createLinearGradient(-r * .65, -r, r * .43, r);
    spectrum.addColorStop(0, "#d5fff1"); spectrum.addColorStop(.30, "#65efd7");
    spectrum.addColorStop(.57, "#aaaeff"); spectrum.addColorStop(.77, "#d699ff");
    spectrum.addColorStop(1, "#ffb778");
    c.fillStyle = spectrum;
    // Batch points by brightness instead of drawing thousands of paths per frame.
    const cos = Math.cos(rotation), sin = Math.sin(rotation);
    bands.forEach((dots, index) => {
      const wave = index / 6;
      c.globalAlpha = .26 + .74 * wave;
      c.beginPath();
      for (const [a, u, v] of dots) {
        const z = v * cos - u * sin;
        const depth = a * ySin + z * yCos;
        if (depth <= 0) continue;
        const x = (u * cos + v * sin) * r;
        const y = (a * yCos - z * ySin) * r;
        const radius = Math.max(.49, r * (.003 + .0032 * wave + .002 * depth) * (compact ? 1.52 : 1));
        c.moveTo(x + radius, y);
        c.arc(x, y, radius, 0, tau);
      }
      c.fill();
    });
    c.globalAlpha = 1;
    orbit(2,true); orbit(1,true);
  });
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const toggle = globe.parentElement.querySelector(".spin-toggle");
  const speed = .00063; // radians per millisecond, one revolution in ten seconds
  let paused = motion.matches, visible = false, frame = 0, previous = 0;
  let drag = null, momentum = 0;
  function move(now) {
    const elapsed = Math.min(now - previous, 80);
    if (elapsed >= 30) {
      rotation += elapsed * (speed + momentum);
      momentum *= Math.exp(-elapsed / 580);
      tilt += (nextTilt - tilt) * .14;
      paint();
      previous = now;
    }
    frame = requestAnimationFrame(move);
  }
  function updateMotion() {
    cancelAnimationFrame(frame);
    toggle.hidden = false;
    toggle.classList.toggle("paused", paused);
    toggle.title = paused ? "Play globe" : "Pause globe";
    toggle.setAttribute("aria-label", toggle.title);
    if (visible && !paused && !drag && !document.hidden) {
      previous = performance.now();
      frame = requestAnimationFrame(move);
    }
  }
  function toggleSpin() {
    paused = !paused;
    momentum = 0;
    updateMotion();
  }
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    updateMotion();
  }).observe(globe);
  document.addEventListener("visibilitychange", updateMotion);
  motion.addEventListener("change", () => {
    paused = motion.matches;
    momentum = 0;
    updateMotion();
  });
  toggle.addEventListener("click", toggleSpin);
  globe.addEventListener("keydown", event => {
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      rotation += event.key === "ArrowLeft" ? -.32 : .32;
      momentum = 0;
      paint();
    } else if (event.key === " " || event.key === "Enter") {
      event.preventDefault();
      if (!event.repeat) toggleSpin();
    }
  });
  globe.addEventListener("pointerdown", event => {
    if (drag || event.button !== 0 || !event.isPrimary) return;
    globe.setPointerCapture(event.pointerId);
    drag = {id:event.pointerId, x:event.clientX, y:event.clientY, t:event.timeStamp, moved:0};
    momentum = 0;
    updateMotion();
  });
  globe.addEventListener("pointermove", event => {
    if (!drag) {
      if (!paused && event.pointerType === "mouse")
        nextTilt = -.28 + (event.offsetY / globe.clientHeight - .5) * .52;
      return;
    }
    if (drag.id !== event.pointerId) return;
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    const angle = dx * tau / Math.max(160, globe.clientWidth);
    rotation += angle;
    tilt = Math.max(-1.2, Math.min(1.2, tilt - dy * 3 / globe.clientHeight));
    const rate = angle / Math.max(8, event.timeStamp - drag.t);
    momentum = .45 * momentum + .55 * Math.max(-.009, Math.min(.009, rate));
    drag.moved += Math.hypot(dx, dy);
    drag.x = event.clientX;
    drag.y = event.clientY;
    drag.t = event.timeStamp;
    paint();
  });
  function release(event) {
    if (!drag || event.pointerId !== drag.id) return;
    const tap = event.type === "pointerup" && drag.moved < 5;
    if (tap) {
      if (paused) rotation += .48;
      else momentum = .0045;
    } else if (event.type !== "pointerup" || event.timeStamp - drag.t > 100) {
      momentum = 0;
    }
    drag = null;
    nextTilt = -.28;
    paint();
    updateMotion();
  }
  for (const event of ["pointerup", "pointercancel", "lostpointercapture"])
    globe.addEventListener(event, release);
  globe.addEventListener("pointerleave", () => { nextTilt = -.28; });
})();
