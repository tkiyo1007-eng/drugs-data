// Add the decorative layer after the winter art is ready. Search and supply data
// do not depend on this script or on the optional artwork loading successfully.
(() => {
  "use strict";
  const base = new URL(".", document.currentScript.src);
  const sheet = document.createElement("link");
  sheet.rel = "stylesheet";
  sheet.href = new URL("snow.css", base).href;
  sheet.addEventListener("load", () => {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", decorate, {once: true});
    } else {
      decorate();
    }
  }, {once: true});
  document.head.append(sheet);

  function element(tag, className) {
    const node = document.createElement(tag);
    node.className = className;
    return node;
  }

  function addSnowmanScene(hero) {
    const scene = element("div", "snow-study");
    scene.setAttribute("aria-hidden", "true");
    const plane = element("div", "snow-plane");
    for (let i = 0; i < 6; i++) plane.append(element("i", "snow-powder"));
    const landing = element("div", "snow-landing");
    const fall = element("div", "snow-fall");
    const flake = element("img", "snow-crystal");
    flake.alt = "";
    flake.src = new URL("snow-crystal.svg", base).href;
    fall.append(flake);
    landing.append(fall, element("i", "snow-glint"));
    plane.append(landing);
    scene.append(plane);
    hero.append(scene);
    return scene;
  }

  function addPrism(host, staticPage) {
    const frost = element("span", "snow-frame");
    frost.setAttribute("aria-hidden", "true");
    frost.dataset.snowPart = "prism";
    for (let i = 0; i < 5; i++) frost.append(document.createElement("i"));
    if (staticPage) {
      // Generated pages render the picture as main::before. Anchor to its lower edge.
      const anchor = element("span", "snow-strip-anchor");
      anchor.setAttribute("aria-hidden", "true");
      anchor.append(frost);
      host.prepend(anchor);
    } else {
      host.append(frost);
    }
    return frost;
  }

  function decorate() {
    if (!document.documentElement.classList.contains("season-winter")) return;
    const targets = [];
    const hero = document.querySelector("#top.search-intro");
    if (hero && !document.documentElement.dataset.konpasu) targets.push(addSnowmanScene(hero));
    for (const id of ["meta", "officialNewsTitle", "watchDashboardTitle"]) {
      const heading = document.getElementById(id);
      if (heading) {
        heading.dataset.snowPart = "heading";
        targets.push(heading);
      }
    }
    const banner = document.querySelector(".modal-winter-banner");
    const main = document.querySelector("html[data-supply-detail] .wrap > main");
    if (banner) targets.push(addPrism(banner, false));
    if (main) targets.push(addPrism(main, true));
    if (!("IntersectionObserver" in window)) return;
    const watch = document.getElementById("watchDashboard");
    const title = document.getElementById("watchDashboardTitle");
    const visible = new Set();
    function play(node) {
      if (!visible.has(node) || (node === title && !watch.open)) return;
      node.setAttribute("data-snow-play", "");
      observer.unobserve(node);
      visible.delete(node);
      if (node === title) watch.removeEventListener("toggle", openWatch);
    }
    function openWatch() { play(title); }
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          visible.add(entry.target);
          play(entry.target);
        } else {
          visible.delete(entry.target);
        }
      }
    }, {threshold: 0.35});
    if (watch && title) watch.addEventListener("toggle", openWatch);
    for (const target of targets) observer.observe(target);
  }
})();
