// Browser errors go to our GlitchTip (mnvibe/core/errors.py), only where the site sets one up (base.html): sent to
// /errors/ on this site, which passes them on, so visitors' addresses never reach GlitchTip. No personal data: no
// cookies, IP addresses or user details; just the page, the browser, the error and the member's role.
(() => {
  const me = document.currentScript;
  if (!window.Sentry || !me) return;
  Sentry.init({
    dsn: me.dataset.dsn,
    tunnel: "/errors/",
    environment: me.dataset.environment,
    release: me.dataset.release,
    sendDefaultPii: false,
    // Not ours: scripts the browser itself puts in the page (Firefox and Brave on iOS run their reader mode and
    // other helpers through window.__firefox__, and fail on pages they don't expect), and browser extensions
    // (runtime.sendMessage is the extension API; the site never calls it).
    ignoreErrors: [/__firefox__/, /runtime\.sendMessage/],
  });
  Sentry.setTag("role", me.dataset.role);
})();
