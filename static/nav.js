// Шапка: вимірює свою висоту (для відступу при прокрутці до розділу) і підсвічує категорію, яку зараз видно.
(() => {
  const header = document.querySelector("header");
  const root = document.documentElement;
  if (header) {
    const setHeight = () => root.style.setProperty("--header-h", header.offsetHeight + "px");
    setHeight();
    addEventListener("resize", setHeight);
    if ("ResizeObserver" in window) new ResizeObserver(setHeight).observe(header);
  }

  const bar = document.getElementById("cat-bar");
  if (!bar) return;
  const links = [...bar.querySelectorAll("a[data-cat]")];
  const items = links
    .map((a) => ({ key: a.dataset.cat, el: document.getElementById(a.hash.slice(1)) }))
    .filter((i) => i.el);
  if (!items.length) return; // не головна сторінка: розділів меню тут немає

  let current = null;
  let forced = null; // категорія, на яку щойно клікнули (доки користувач сам не почне прокручувати)
  let ticking = false;

  const setActive = (id) => {
    links.forEach((a) => {
      const on = a.dataset.cat === id;
      a.classList.toggle("active", on);
      if (on) {
        a.setAttribute("aria-current", "true");
        bar.scrollTo({ left: a.offsetLeft - (bar.clientWidth - a.offsetWidth) / 2, behavior: "smooth" });
      } else {
        a.removeAttribute("aria-current");
      }
    });
  };

  const update = () => {
    ticking = false;
    let id = forced;
    if (!id) {
      const limit = (header ? header.offsetHeight : 0) + 24;
      id = items[0].key;
      for (const it of items) if (it.el.getBoundingClientRect().top <= limit) id = it.key;
      if (innerHeight + scrollY >= root.scrollHeight - 2) id = items[items.length - 1].key;
    }
    if (id !== current) {
      current = id;
      setActive(id);
    }
  };
  const request = () => {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(update);
    }
  };

  addEventListener("scroll", request, { passive: true });
  addEventListener("resize", request);
  for (const ev of ["wheel", "touchstart", "keydown"]) addEventListener(ev, () => { forced = null; }, { passive: true });
  links.forEach((a) => a.addEventListener("click", () => { forced = a.dataset.cat; request(); }));
  request();
})();
