// Loaded in <head> on every page, after /ui-prefs.js, so it sees the synced prefs.
// Remembers the page you are on (home tab, run, result, response, portfolio) and, when the app's
// home page is opened from outside the app, goes straight back there. "From outside" covers the
// plain address and the ones the browser fills in from history ("localhost:3001/#runs"), bookmarks
// and the App Launcher. Clicks inside the app (header tabs, Archive), reloads and Back are left alone.
(function () {
  var KEY = "ai-stock-scorer:lastPage";
  var isHome = location.pathname === "/" || location.pathname === "/index.html";

  function navigationType() {
    try {
      var entry = performance.getEntriesByType("navigation")[0];
      return entry ? entry.type : "navigate";
    } catch (error) { return "navigate"; }
  }

  function cameFromThisApp() {
    try { return !!document.referrer && new URL(document.referrer).origin === location.origin; }
    catch (error) { return false; }
  }

  function restoreOrSave() {
    try {
      if (isHome && !location.search && navigationType() === "navigate" && !cameFromThisApp()) {
        var saved = localStorage.getItem(KEY);
        var here = "/" + location.hash;
        // Same-site paths only ("/run.html?id=5", "/#runs"); "//host" would leave the app.
        if (saved && saved !== here && saved.charAt(0) === "/" && saved.charAt(1) !== "/") {
          location.replace(withoutScroll(saved));
          return;
        }
      }
    } catch (error) {}
    save();
  }

  // Pages note how far down you were ("y=9467") so Back from a stock returns to that row.
  // A page reopened later starts at the top instead, so that is not part of the place.
  function withoutScroll(page) {
    var match = page.match(/^([^?#]*)(\?[^#]*)?(#.*)?$/);
    if (!match || !match[2]) return page;
    var params = new URLSearchParams(match[2]);
    params.delete("y");
    var search = params.toString();
    return match[1] + (search ? "?" + search : "") + (match[3] || "");
  }

  function save() {
    // On the home page keep only the tab: "?editRun=" is a one-off action, not a place.
    var page = isHome ? "/" + location.hash : withoutScroll(location.pathname + location.search + location.hash);
    try {
      if (localStorage.getItem(KEY) !== page) localStorage.setItem(KEY, page);
    } catch (error) {}
  }

  // Only a move made in this tab counts. Tabs left open in the background never re-save when
  // you switch back to them: closing a run's tab often lands on an older scorer tab, and that
  // tab must not overwrite the run you were on.
  // Pages update their own address as you sort or filter (run.html), so follow those too.
  ["pushState", "replaceState"].forEach(function (name) {
    var original = history[name];
    history[name] = function () {
      var before = location.href;
      var result = original.apply(this, arguments);
      if (location.href !== before) save();
      return result;
    };
  });
  window.addEventListener("hashchange", save);
  // Back/Forward can show a page from the browser's memory without loading it again.
  window.addEventListener("pageshow", function (event) { if (event.persisted) save(); });

  // Chrome may load a page in the background while you type its address (prerendering).
  // Wait until it is actually shown, or a page you only half-typed would count as a visit.
  if (document.prerendering) {
    document.addEventListener("prerenderingchange", restoreOrSave, { once: true });
  } else {
    restoreOrSave();
  }
})();
