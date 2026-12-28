// Shared by the search screen and the generated product and item pages.
(function () {
  "use strict";
  const base = new URL(".", document.currentScript.src);
  const root = document.documentElement;
  const names = ["halloween", "autumn", "winter"];
  const winter = { starts: Date.parse("2026-12-01T00:00:00+09:00"), ends: null };
  const home = location.pathname === base.pathname || location.pathname === base.pathname + "index.html";
  // こんぱすの初登場。年末の挨拶は今回のみ。供給データの基準日とは独立。
  const debut = Date.parse("2026-12-28T00:00:00+09:00");
  const newYear = Date.parse("2027-01-01T00:00:00+09:00");
  const preview = new URLSearchParams(location.search).get("season");
  let override = names.includes(preview) || preview === "off" ? preview : null;

  // Follow local preview links without altering share URLs, canonicals or saved appearances.
  if (["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) {
    try {
      const key = "dsnLocalSeasonPreview";
      const fromThisSite = document.referrer && new URL(document.referrer).origin === location.origin;
      if (override) sessionStorage.setItem(key, override);
      else if (!preview && fromThisSite) override = sessionStorage.getItem(key);
      else sessionStorage.removeItem(key);
    } catch { /* A standalone preview also works when storage is disabled. */ }
  }

  // Static detail templates have no selector of their own. Respect a choice
  // made on the search page and follow the OS when no preference is saved.
  if (/\/(?:items|products)\/[^/]+\.html$/.test(location.pathname)) {
    const itemDetail = /\/items\/[0-9A-Z]{12}\.html$/.test(location.pathname);
    const productDetail = /\/products\/(?!index\.html$)[^/]+\.html$/.test(location.pathname);
    root.toggleAttribute("data-supply-detail", itemDetail || productDetail);
    const system = matchMedia("(prefers-color-scheme: dark)");
    const syncAppearance = () => {
      let saved;
      try { saved = localStorage.getItem("drugSupplyNaviAppearanceV1"); } catch {}
      root.dataset.winterAppearance = saved === "light" || saved === "dark"
        ? saved : system.matches ? "dark" : "light";
    };
    syncAppearance();
    system.addEventListener("change", syncAppearance);
    window.addEventListener("pageshow", syncAppearance);
    window.addEventListener("storage", syncAppearance);
  }

  let stylesheet;
  let timer;
  function applySeason() {
    const now = Date.now();
    const jstTime = now + 9 * 3600000;
    const month = new Date(jstTime).getUTCMonth() + 1;
    let active = override;
    if (!active) {
      if (now >= winter.starts && (winter.ends === null || now < winter.ends)) active = "winter";
      else if (month === 11) active = "autumn";
      else if (month === 10) active = "halloween";
    }
    for (const name of names) root.classList.toggle("season-" + name, name === active);
    if (home && active === "winter" && now >= debut) {
      root.dataset.konpasu = now < newYear ? "bow" : "guide";
    } else {
      delete root.dataset.konpasu;
    }
    if (active === "winter" && !stylesheet) {
      stylesheet = document.createElement("link");
      stylesheet.rel = "stylesheet";
      stylesheet.setAttribute("blocking", "render");
      stylesheet.href = new URL("winter/theme.css", base).href;
      stylesheet.addEventListener("load", () => {
        if (!home && !root.hasAttribute("data-supply-detail")) return;
        const script = document.createElement("script");
        script.src = new URL("winter/snow.js", base).href;
        document.head.append(script);
      }, { once: true });
      stylesheet.addEventListener("error", () => {
        stylesheet.remove();
        stylesheet = null;
      }, { once: true });
      document.head.append(stylesheet);
    }
    clearTimeout(timer);
    timer = setTimeout(applySeason, 86400000 - jstTime % 86400000 + 50);
  }
  applySeason();
  window.addEventListener("online", applySeason);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) applySeason(); });
  window.addEventListener("pageshow", applySeason);
})();
