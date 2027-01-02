"use strict";
(() => {
  const form = document.getElementById("google-login");
  const hint = document.getElementById("google-hint");
  const registering = form.dataset.purpose === "register";
  if (!window.google?.accounts?.id) {
    hint.textContent = "Google sign-in is unavailable. Check your connection and reload this page.";
    return;
  }
  google.accounts.id.initialize({
    client_id: form.dataset.googleId,
    nonce: form.dataset.nonce,
    auto_select: false,
    callback: ({credential}) => {
      form.elements.credential.value = credential;
      form.requestSubmit();
    },
  });
  google.accounts.id.renderButton(document.getElementById("google-button"),
    {type: "standard", text: registering ? "signup_with" : "signin_with", theme: "filled_black", size: "large", shape: "pill"});
  hint.textContent = registering ? "Use the lead’s Google account only." :
    form.dataset.purpose === "team" ? "Google sign-in is for the team lead." :
    form.elements.current_password ? "Confirm your current credentials before choosing Google." :
    "Select the exact Google address your organiser approved.";
})();
