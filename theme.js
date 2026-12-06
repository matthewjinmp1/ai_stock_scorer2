// Loaded in <head> on every page, after /ui-prefs.js, so the saved Light/Dark choice is applied
// before the first paint. A first visit follows the Mac's setting. common.js owns the toggle.
(function () {
  var theme = null;
  try { theme = localStorage.getItem("ai-stock-scorer:theme"); } catch (error) {}
  if (theme !== "light" && theme !== "dark") {
    theme = window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  document.documentElement.dataset.theme = theme;
})();
