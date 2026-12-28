"use strict";
(() => {
  const form = document.getElementById("google-login");
  const hint = document.getElementById("google-hint");
  if (!window.google?.accounts?.id) {
    hint.textContent = "Google sign-in is unavailable. Check your connection or use your credentials.";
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
    {type: "standard", theme: "filled_black", size: "large", shape: "pill"});
  hint.textContent = form.elements.current_password ? "Confirm your current credentials before choosing Google." :
    "First time? Sign in above and connect Google in My account.";
})();
