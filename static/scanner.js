"use strict";
(() => {
  const get = (id) => document.getElementById(id);
  const video = get("video"),
    upload = get("upload"),
    start = get("start"),
    info = get("scan-status"),
    choose = get("choose"),
    retry = get("retry"),
    area = get("scan");
  const canvas = document.createElement("canvas"),
    ctx = canvas.getContext("2d", { willReadFrequently: true });
  let stream = null,
    pending = null,
    timer = null,
    reading = false;
  function say(text, type = "") {
    info.className = "notice " + type;
    info.textContent = text;
  }
  function stop() {
    if (stream) stream.getTracks().forEach((t) => t.stop());
    clearTimeout(timer);
    stream = null;
    video.srcObject = null;
    video.hidden = true;
    get("placeholder").hidden = false;
    start.textContent = "Start camera";
  }
  function lock(value) {
    start.disabled = choose.disabled = retry.disabled = value;
  }
  function decode(source, w, h) {
    const scale = Math.min(1, 1000 / Math.max(w, h));
    canvas.width = Math.round(w * scale);
    canvas.height = Math.round(h * scale);
    ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
    return jsQR(
      ctx.getImageData(0, 0, canvas.width, canvas.height).data,
      canvas.width,
      canvas.height,
    )?.data;
  }
  async function check(token) {
    if (reading || !token) return;
    stop();
    reading = true;
    lock(true);
    pending = token;
    retry.hidden = true;
    say("Confirming with the server…");
    const controller = new AbortController(),
      timeout = setTimeout(() => controller.abort(), 9000);
    try {
      const r = await fetch(area.dataset.endpoint, {
        method: "POST",
        redirect: "error",
        signal: controller.signal,
        headers: {
          "X-CSRFToken": area.querySelector("[name=csrfmiddlewaretoken]").value,
        },
        body: new URLSearchParams({ token }),
      });
      if (r.status >= 500) throw new Error();
      const data = await r.json();
      if (r.ok)
        say(
          (data.new ? "Checked in" : "Already checked in") +
            " · " +
            data.name +
            " (" +
            data.id +
            ") · " +
            data.time +
            " IST",
          "success",
        );
      else say(data.error || "Badge rejected.", "error");
      pending = null;
    } catch {
      say(
        "Check-in unconfirmed. Retry, sign in again if needed, or use the paper roster.",
        "error",
      );
      retry.hidden = false;
    } finally {
      clearTimeout(timeout);
      reading = false;
      lock(false);
    }
  }
  function frame() {
    if (!stream) return;
    if (video.readyState >= 2) {
      const token = decode(video, video.videoWidth, video.videoHeight);
      if (token) {
        check(token);
        return;
      }
    }
    timer = setTimeout(frame, 160);
  }
  start.addEventListener("click", async () => {
    if (stream) {
      stop();
      say("Camera stopped.");
      return;
    }
    lock(true);
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      video.srcObject = stream;
      video.hidden = false;
      get("placeholder").hidden = true;
      await video.play();
      start.textContent = "Stop camera";
      say("Hold one badge in view.");
      timer = setTimeout(frame, 100);
    } catch {
      stop();
      say(
        "Camera unavailable. Use localhost or HTTPS, allow camera access, or select an image.",
        "error",
      );
    } finally {
      lock(false);
    }
  });
  choose.addEventListener("click", () => {
    stop();
    upload.click();
  });
  upload.addEventListener("change", async () => {
    const file = upload.files[0];
    upload.value = "";
    if (!file) return;
    try {
      lock(true);
      const image = await createImageBitmap(file);
      const token = decode(image, image.width, image.height);
      image.close();
      if (!token) throw new Error();
      await check(token);
    } catch {
      say("No readable QR code. Choose a clear image of the badge.", "error");
    } finally {
      lock(false);
    }
  });
  retry.addEventListener("click", () => check(pending));
  if (typeof window.jsQR === "function") {
    lock(false);
    say("Ready to scan");
  } else {
    say("Scanner unavailable. Use Manual attendance or reload this page.", "error");
  }
  window.addEventListener("pagehide", stop);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stop();
  });
})();
