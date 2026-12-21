// Loaded in <head> on every page, after /ui-prefs.js, so it sees the synced prefs.
// Remembers the page you are on (home tab, run, result, response, portfolio) and, when the app is
// opened at its plain address, goes straight back there. Links inside the app always carry a
// #tab or ?id, so they are never redirected.
(function () {
  var KEY = "ai-stock-scorer:lastPage";
  var isHome = location.pathname === "/" || location.pathname === "/index.html";

  try {
    if (isHome && !location.search && !location.hash) {
      var saved = localStorage.getItem(KEY);
      // Same-site paths only ("/run.html?id=5", "/#runs"); "//host" would leave the app.
      if (saved && saved !== "/" && saved.charAt(0) === "/" && saved.charAt(1) !== "/") {
        location.replace(saved);
        return;
      }
    }
  } catch (error) {}

  function save() {
    // On the home page keep only the tab: "?editRun=" is a one-off action, not a place.
    var page = isHome ? "/" + location.hash : location.pathname + location.search + location.hash;
    try {
      if (localStorage.getItem(KEY) !== page) localStorage.setItem(KEY, page);
    } catch (error) {}
  }

  // Pages update their own address as you sort or filter (run.html), so follow those too.
  ["pushState", "replaceState"].forEach(function (name) {
    var original = history[name];
    history[name] = function () {
      var result = original.apply(this, arguments);
      save();
      return result;
    };
  });
  window.addEventListener("hashchange", save);
  // With several tabs open, the one you are looking at is the page you are on, not the one
  // that loaded last. pageshow covers coming back with the Back button.
  window.addEventListener("focus", save);
  window.addEventListener("pageshow", save);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") save();
  });
  save();
})();
