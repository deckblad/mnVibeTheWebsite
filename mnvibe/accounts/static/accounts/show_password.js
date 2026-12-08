// A Show/Hide button after every password box, so a long password can be
// checked before it's sent.
(() => {
  document.querySelectorAll('input[type="password"]').forEach((input, i) => {
    input.id ||= `password-${i}`;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "show-password";
    button.textContent = "Show";
    button.setAttribute("aria-controls", input.id);
    button.setAttribute("aria-pressed", "false");
    button.setAttribute("aria-label", `Show ${input.labels?.[0]?.textContent.replace(/:$/, "").trim() || "password"}`);
    button.addEventListener("click", () => {
      const shown = input.type === "password";
      input.type = shown ? "text" : "password";
      button.textContent = shown ? "Hide" : "Show";
      button.setAttribute("aria-pressed", String(shown));
    });
    input.after(button);
  });
})();
