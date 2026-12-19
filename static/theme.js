// Світла/темна тема: вибір користувача зберігається в браузері. Скрипт підключено в <head> без defer,
// щоб тема виставилась до першого малювання сторінки і не було «миготіння».
(() => {
  const DEFAULT = "dark"; // "dark", "light" або "auto" (як налаштовано в системі користувача)
  const KEY = "theme";
  const root = document.documentElement;
  const system = () => (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");

  let stored = null;
  try { stored = localStorage.getItem(KEY); } catch (e) { /* сховище недоступне: не страшно */ }
  const initial = stored === "light" || stored === "dark" ? stored : DEFAULT === "auto" ? system() : DEFAULT;
  root.setAttribute("data-bs-theme", initial);

  document.addEventListener("DOMContentLoaded", () => {
    const btn = document.getElementById("theme-toggle");
    if (!btn) return;
    const paint = () => {
      const dark = root.getAttribute("data-bs-theme") === "dark";
      btn.textContent = dark ? "☀" : "☾";
      btn.setAttribute("aria-label", dark ? "Включить светлую тему" : "Включить тёмную тему");
      btn.title = btn.getAttribute("aria-label");
      btn.hidden = false;
    };
    btn.addEventListener("click", () => {
      const next = root.getAttribute("data-bs-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-bs-theme", next);
      try { localStorage.setItem(KEY, next); } catch (e) { /* ігноруємо */ }
      paint();
    });
    paint();
  });
})();
