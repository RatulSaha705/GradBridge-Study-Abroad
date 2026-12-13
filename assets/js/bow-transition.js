(function () {
  "use strict";

  var REST = 98, PULL = 130, MAXN = REST + PULL, A = 11 * Math.PI / 180;
  var fx, rig, aw, str, limbL, limbR, trail, cover;
  var S = 0.7, busy = false, finished = false;

  var CSS =
    "#bowfx{position:fixed;inset:0;z-index:99999;display:none;overflow:hidden;--bf-bg:#FBF5EC}" +
    "#bowfx.on{display:block}" +
    "#bowfx .bf-veil{position:absolute;inset:0;background:var(--bf-bg);opacity:0;transition:opacity .15s}" +
    "#bowfx.go .bf-veil{opacity:.93}" +
    "#bowfx .bf-rig{position:absolute;left:50%;margin-left:-190px;bottom:0;width:380px;height:440px;transform-origin:50% 100%}" +
    "#bowfx .bf-bow{position:absolute;left:0;top:180px;width:380px;height:260px}" +
    "#bowfx .bf-aw{position:absolute;left:178px;top:0;width:24px;height:240px;transform:translateY(38px);will-change:transform}" +
    "#bowfx .bf-aw svg{display:block;width:24px;height:240px;overflow:visible}" +
    "#bowfx .bf-cover{position:absolute;inset:0;background:var(--bf-bg);clip-path:circle(0px at 50% 0)}" +
    "#bowfx.arrive .bf-rig,#bowfx.arrive .bf-veil{display:none}";

  var HTML =
    '<div class="bf-veil"></div>' +
    '<div class="bf-rig">' +
    '<svg class="bf-bow" viewBox="0 0 380 260" aria-hidden="true"><defs><g id="bf-limb">' +
    '<path d="M172,60 C150,50 120,46 96,55 C68,66 48,86 30,95 L27,100 C27,103 29,104 31,103 C56,96 78,80 100,73 C122,66 150,70 172,82 Z" fill="#9C3F1D"/>' +
    '<path d="M168,62 C150,53 122,50 98,59 C76,68 58,82 40,92" fill="none" stroke="#D9774F" stroke-width="3" stroke-linecap="round"/>' +
    '<path d="M168,80 C150,71 124,68 102,75 C82,81 62,94 38,102" fill="none" stroke="#6E2A12" stroke-width="1.6" stroke-linecap="round"/>' +
    '<circle cx="108" cy="60" r="3.4" fill="#F2A71F"/><circle cx="121" cy="57" r="3.1" fill="#F2A71F"/><circle cx="134" cy="57" r="2.7" fill="#F2A71F"/>' +
    '<path d="M32,96 C20,100 12,90 18,82 C23,76 31,79 30,86" fill="none" stroke="#F2A71F" stroke-width="4" stroke-linecap="round"/>' +
    '<rect x="26" y="91" width="9" height="11" rx="2" fill="#2B3A4C"/></g></defs>' +
    '<use class="bf-l" href="#bf-limb"/>' +
    '<use class="bf-r" href="#bf-limb" transform="translate(380 0) scale(-1 1)"/>' +
    '<rect x="168" y="58" width="44" height="24" rx="7" fill="#2B3A4C"/>' +
    '<rect x="172" y="62" width="36" height="3" rx="1.5" fill="#4A5F78"/>' +
    '<rect x="171" y="55" width="9" height="30" rx="3" fill="#F2A71F"/>' +
    '<rect x="200" y="55" width="9" height="30" rx="3" fill="#F2A71F"/>' +
    '<polyline class="bf-str" points="30,98 190,98 350,98" fill="none" stroke="#2B3A4C" stroke-width="1.8" stroke-linejoin="round"/></svg>' +
    '<div class="bf-aw"><svg viewBox="0 0 24 240" aria-hidden="true">' +
    '<line class="bf-trail" x1="12" y1="246" x2="12" y2="246" stroke="#BC5530" stroke-width="3" stroke-dasharray="1 8" stroke-linecap="round"/>' +
    '<rect x="10.5" y="22" width="3" height="206" fill="#2B3A4C"/>' +
    '<polygon points="12,0 22,30 12,24 2,30" fill="#F2A71F"/><polygon points="12,0 22,30 12,24" fill="#BC5530"/>' +
    '<polygon points="12,212 23,225 23,240 12,232 1,240 1,225" fill="#1B5E55"/>' +
    '<polygon points="12,212 23,225 23,240 12,232" fill="#2E8B7A"/></svg></div>' +
    '</div>' +
    '<div class="bf-cover"></div>';

  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function tween(ms, fn) {
    return new Promise(function (res) {
      var t0 = performance.now();
      (function f(n) {
        var t = Math.max(0, Math.min(1, (n - t0) / ms));
        fn(t);
        t < 1 ? requestAnimationFrame(f) : res();
      })(t0);
    });
  }

  function build() {
    if (fx) return;
    var st = document.createElement("style");
    st.textContent = CSS;
    document.head.appendChild(st);
    fx = document.createElement("div");
    fx.id = "bowfx";
    fx.setAttribute("aria-hidden", "true");
    fx.innerHTML = HTML;
    document.body.appendChild(fx);
    rig = fx.querySelector(".bf-rig");
    aw = fx.querySelector(".bf-aw");
    str = fx.querySelector(".bf-str");
    limbL = fx.querySelector(".bf-l");
    limbR = fx.querySelector(".bf-r");
    trail = fx.querySelector(".bf-trail");
    cover = fx.querySelector(".bf-cover");
  }
  function layout() {
    S = Math.max(0.5, Math.min(0.8, window.innerHeight / 760));
    rig.style.transform = "scale(" + S + ")";
  }
  function bow(n) {
    var p = (n - REST) / PULL, th = -A * p, c = Math.cos(th), s = Math.sin(th);
    var tx = 172 - 142 * c - 28 * s, ty = 70 - 142 * s + 28 * c, deg = th * 180 / Math.PI;
    limbL.setAttribute("transform", "rotate(" + deg + " 172 70)");
    limbR.setAttribute("transform", "translate(380 0) scale(-1 1) rotate(" + deg + " 172 70)");
    str.setAttribute("points", tx + "," + ty + " 190," + n + " " + (380 - tx) + "," + ty);
  }
  function arrAt(ay) { aw.style.transform = "translateY(" + ay + "px)"; }
  function follow(n) { bow(n); arrAt(n - 60); }
  function radius() { return Math.hypot(window.innerWidth, window.innerHeight) * 1.05; }

  function go(url) {
    if (finished) return;
    finished = true;
    // Remember the exact colour the screen is covered with, so the next page
    // starts from the same colour (no jump between pages).
    var col = (fx && fx.style.getPropertyValue("--bf-bg")) || "#FBF5EC";
    try { sessionStorage.setItem("bowArrive", col); } catch (e) {}
    window.location.href = url;
  }

  function begin() {
    build(); layout();
    var bg = getComputedStyle(document.body).backgroundColor;
    if (!bg || bg === "rgba(0, 0, 0, 0)") bg = "#FBF5EC";
    fx.style.setProperty("--bf-bg", bg);
    fx.className = "on";
    void fx.offsetWidth;
    fx.className = "on go";
    aw.style.visibility = "visible";
    trail.setAttribute("y2", 246);
    cover.style.clipPath = "circle(0px at 50% 0)";
    follow(REST);
    return wait(120);
  }
  async function pullBack() {
    await tween(550, function (t) {
      var e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      follow(REST + PULL * e);
    });
    await tween(120, function (t) { follow(MAXN + Math.sin(t * 40) * 1.2 * (1 - t)); });
    follow(MAXN);
  }
  async function fire() {
    await tween(95, function (t) { follow(MAXN - PULL * Math.pow(t, 1.6)); });
    var v = 3.2, H = window.innerHeight;
    var hitAy = 440 - H / S, exitAy = hitAy - 250;
    var total = (38 - exitAy) / v;
    trail.setAttribute("y2", 246 + 150);
    var hit = false, coverDone = Promise.resolve();
    await tween(total, function (t) {
      var tau = t * total, ay = 38 - v * tau;
      bow(REST - 18 * Math.exp(-tau / 70) * Math.sin(tau * 0.12));
      arrAt(ay);
      if (!hit && ay <= hitAy + 4) {
        hit = true;
        var R = radius();
        coverDone = tween(450, function (k) {
          cover.style.clipPath = "circle(" + (R * (1 - Math.pow(1 - k, 2))) + "px at 50% 0)";
        });
      }
    });
    await coverDone;
  }
  async function cancel() {
    var from = MAXN;
    await tween(300, function (t) {
      var tau = t * 300;
      follow(REST + (from - REST) * Math.exp(-tau / 60) * Math.cos(tau * 0.09));
    });
    follow(REST);
    fx.className = "";
    busy = false;
  }

  async function shoot(url) {
    if (busy) return;
    busy = true; finished = false;
    var guard = setTimeout(function () { go(url); }, 3500);
    await begin();
    await pullBack();
    await fire();
    clearTimeout(guard);
    go(url);
  }

  async function submitForm(form, submitter) {
    if (busy) return;
    busy = true; finished = false;

    var body = new FormData(form);
    if (submitter && submitter.name) body.append(submitter.name, submitter.value);
    var ctl = window.AbortController ? new AbortController() : null;
    var timer = setTimeout(function () { if (ctl) ctl.abort(); }, 15000);

    var req = fetch(form.getAttribute("action") || window.location.href, {
      method: (form.getAttribute("method") || "POST").toUpperCase(),
      body: body,
      credentials: "same-origin",
      headers: { "X-Bow": "1", "Accept": "application/json" },
      signal: ctl ? ctl.signal : undefined
    }).then(function (r) {
      var ct = r.headers.get("content-type") || "";
      if (ct.indexOf("application/json") !== -1) return r.json().then(function (j) { return { json: j }; });
      return r.text().then(function (t) { return { html: t, url: r.url, redirected: r.redirected }; });
    }).catch(function () { return { fail: true }; });

    await begin();
    await pullBack();
    var res = await req;
    clearTimeout(timer);

    if (res.json && res.json.redirect) {
      await fire();
      go(res.json.redirect);
    } else if (res.html) {
      await cancel();
      document.open(); document.write(res.html); document.close();
      if (res.redirected) { try { history.replaceState(null, "", res.url); } catch (e) {} }
    } else {
      await cancel();
      form.submit();
    }
  }

  async function arrive(col) {
    build();
    // Start from the same colour the previous page ended on.
    if (!col || col === "1") col = getComputedStyle(document.body).backgroundColor;
    if (col && col !== "rgba(0, 0, 0, 0)") fx.style.setProperty("--bf-bg", col);
    fx.className = "on arrive";
    var R = radius();
    cover.style.opacity = "1";
    cover.style.clipPath = "circle(" + R + "px at 50% 0)";
    // Our cover is now on screen, so drop the early cover from base.html.
    document.documentElement.classList.remove("bow-arriving");
    // Let web fonts settle (max 350 ms) so text doesn't jump during the reveal.
    try { if (document.fonts && document.fonts.ready) await Promise.race([document.fonts.ready, wait(350)]); } catch (e) {}
    await wait(30);
    // Smooth reveal: the cover shrinks toward the top and fades out together.
    await tween(700, function (t) {
      var e = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      cover.style.clipPath = "circle(" + (R * (1 - e)) + "px at 50% 0)";
      cover.style.opacity = String(1 - Math.max(0, (t - 0.3) / 0.7));
    });
    fx.className = "";
    cover.style.opacity = "";
  }

  function reduced() {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  document.addEventListener("click", function (e) {
    var a = e.target.closest ? e.target.closest("[data-bow]") : null;
    if (!a) return;
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var url = a.getAttribute("data-bow-href") || a.href;
    if (!url || reduced()) return;
    e.preventDefault();
    shoot(url);
  });

  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (!f || !f.matches || !f.matches("form[data-bow-form]")) return;
    if (e.defaultPrevented || reduced()) return;
    e.preventDefault();
    submitForm(f, e.submitter);
  });

  window.addEventListener("pageshow", function (e) {
    if (e.persisted && fx) { fx.className = ""; busy = false; finished = false; }
  });

  try {
    var arriveCol = sessionStorage.getItem("bowArrive");
    if (arriveCol) {
      sessionStorage.removeItem("bowArrive");
      arrive(arriveCol);
    }
  } catch (e) {}
  document.documentElement.classList.remove("bow-arriving");

  window.BowTransition = { shoot: shoot };
})();