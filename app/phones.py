import re


def norm_phone(phone: str) -> str:
    """Лише цифри у форматі 380XXXXXXXXX: +38 050 123 45 67, 0501234567 і 80501234567 — один номер."""
    d = re.sub(r"\D", "", phone or "")
    if d.startswith("00"):
        d = d[2:]
    if len(d) == 10 and d.startswith("0"):
        d = "38" + d
    elif len(d) == 11 and d.startswith("80"):
        d = "3" + d
    return d
