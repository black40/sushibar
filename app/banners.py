"""Банери, акції й блок «Про нас»: типи та перевірка полів форми (без залежності від бази)."""
import re

KINDS = {
    "hero": "Головний банер (угорі сторінки)",
    "promo": "Акція",
    "about": "Блок «Про нас»",
}
# посилання: сторінка сайту («/…», але не «//…»), повна адреса http(s)://…, якір («#menu») або телефон («tel:+380…»);
# javascript: та інші схеми відхиляються
LINK_RE = re.compile(r"^(/($|[^/\\\s]\S*)|https?://[^\s/]\S*|#[\w-]+|tel:\+?[\d\s()-]{5,25})$")


def parse_form(form) -> tuple[dict, list[str]]:
    v = {k: str(form.get(k) or "").strip() for k in ("kind", "title", "text", "button_text", "link")}
    v["published"] = form.get("published") == "on"
    errors = []
    if v["kind"] not in KINDS:
        errors.append("Оберіть тип")
    if not v["title"]:
        errors.append("Заголовок обов'язковий")
    if len(v["title"]) > 120:
        errors.append("Заголовок не довший за 120 символів")
    limit = 3000 if v["kind"] == "about" else 600
    if len(v["text"]) > limit:
        errors.append(f"Текст не довший за {limit} символів")
    if len(v["button_text"]) > 40:
        errors.append("Текст кнопки не довший за 40 символів")
    if v["link"] and (len(v["link"]) > 300 or not LINK_RE.match(v["link"])):
        errors.append("Посилання: «/…» (сторінка сайту), https://…, #якір або tel:+380…")
    try:
        v["position"] = int(str(form.get("position") or "0"))
        if not -999 <= v["position"] <= 999:
            raise ValueError
    except ValueError:
        v["position"] = 0
        errors.append("Порядок: ціле число від -999 до 999")
    return v, errors
