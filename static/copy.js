// Кнопки «Скопіювати номер / посилання» на сторінці замовлення. Без JavaScript кнопок просто немає.
(() => {
  const buttons = document.querySelectorAll("[data-copy], [data-copy-url]");
  if (!buttons.length) return;

  const copy = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (e) { /* буфер недоступний (наприклад, http не на localhost): пробуємо запасний спосіб */ }
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.className = "visually-hidden";
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      return ok;
    } catch (e) {
      return false;
    }
  };

  buttons.forEach((btn) => {
    btn.hidden = false;
    const label = btn.textContent;
    btn.addEventListener("click", async () => {
      const text = btn.hasAttribute("data-copy-url") ? location.origin + location.pathname : btn.dataset.copy;
      btn.textContent = (await copy(text)) ? "Скопійовано ✓" : "Не вдалося скопіювати";
      setTimeout(() => { btn.textContent = label; }, 2000);
    });
  });
})();
