/* Small behaviours, kept in a static file so the site works under a strict Content-Security-Policy. */
(function () {
  var root = document.documentElement;

  function setNav(open) {
    root.classList.toggle("nav-open", open);
    var b = document.querySelectorAll("[data-drawer]");
    for (var i = 0; i < b.length; i++) { b[i].setAttribute("aria-expanded", open ? "true" : "false"); }
  }

  document.addEventListener("submit", function (e) {
    var f = e.target;
    var m = f.getAttribute && f.getAttribute("data-confirm");
    if (m && !window.confirm(m)) { e.preventDefault(); return; }
    // Prevent double submits; disabled after the browser has built the form data.
    var btn = e.submitter || f.querySelector("button:not([type]),button[type=submit]");
    if (btn && !e.defaultPrevented) {
      setTimeout(function () { btn.setAttribute("aria-busy", "true"); }, 0);
      setTimeout(function () { btn.removeAttribute("aria-busy"); }, 8000);
    }
  });

  document.addEventListener("click", function (e) {
    var t = e.target;
    if (t.closest("[data-print]")) { e.preventDefault(); window.print(); return; }

    var d = t.closest("[data-drawer]");
    if (d) { e.preventDefault(); setNav(!root.classList.contains("nav-open")); return; }
    if (t.closest(".scrim") || (root.classList.contains("nav-open") && t.closest(".side nav a"))) { setNav(false); }

    var x = t.closest("[data-dismiss]");
    if (x) { var fl = x.closest(".flash"); if (fl) { fl.remove(); } return; }

    var b = t.closest("[data-toggle]");
    if (b) {
      var i = document.getElementById(b.getAttribute("data-toggle"));
      if (i) { var s = i.type === "password"; i.type = s ? "text" : "password"; b.textContent = s ? "Hide" : "Show"; }
    }

    // close the user menu when clicking elsewhere
    var menus = document.querySelectorAll("details.umenu[open]");
    for (var k = 0; k < menus.length; k++) { if (!menus[k].contains(t)) { menus[k].removeAttribute("open"); } }
  });

  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") { return; }
    setNav(false);
    var menus = document.querySelectorAll("details.umenu[open]");
    for (var k = 0; k < menus.length; k++) { menus[k].removeAttribute("open"); }
  });

  window.addEventListener("resize", function () { if (window.innerWidth > 1024) { setNav(false); } });

  // success messages fade away on their own; errors stay until dismissed
  var ok = document.querySelectorAll(".flash.success");
  for (var j = 0; j < ok.length; j++) { (function (el) { setTimeout(function () { if (el.parentNode) { el.remove(); } }, 7000); })(ok[j]); }

  // request form: choosing a type fills in its usual route
  var pe = document.getElementById("presets"), t = document.getElementById("id_req_type");
  if (pe && t) {
    var P = JSON.parse(pe.textContent);
    t.addEventListener("change", function () {
      var r = P[t.value] || [];
      if (!r.length) { return; }
      for (var i = 1; i <= 5; i++) { var s = document.getElementById("id_route_" + i); if (s) { s.value = r[i - 1] || ""; } }
    });
  }
})();
