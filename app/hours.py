"""Години роботи: чиста логіка без бази й веб-фреймворку."""
import re
from datetime import timedelta

DAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "нд"]
DAYS_ACC = ["у понеділок", "у вівторок", "у середу", "у четвер", "у п'ятницю", "у суботу", "у неділю"]
DAYS_NEXT = ["наступного понеділка", "наступного вівторка", "наступної середи", "наступного четверга",
             "наступної п'ятниці", "наступної суботи", "наступної неділі"]
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def to_min(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def _inside(today, prev, cur: int) -> bool:
    if today:
        o, c = to_min(today[0]), to_min(today[1])
        if (o <= cur < c) if c > o else cur >= o:  # якщо закриття не пізніше відкриття, зміна триває за північ
            return True
    if prev:
        o, c = to_min(prev[0]), to_min(prev[1])
        if c <= o and cur < c:
            return True
    return False


def is_open(hours: dict, now) -> bool:
    if not hours:  # години не задано: вважаємо, що працюємо
        return True
    wd = now.weekday()
    return _inside(hours.get(str(wd)), hours.get(str((wd - 1) % 7)), now.hour * 60 + now.minute)


def next_open(hours: dict, now) -> str | None:
    cur, wd = now.hour * 60 + now.minute, now.weekday()
    for off in range(8):
        d = (wd + off) % 7
        day = hours.get(str(d))
        if not day or (off == 0 and to_min(day[0]) <= cur):
            continue
        at = "об" if day[0].startswith("11:") else "о"  # милозвучність: «об 11:00», «о 10:00»
        if off <= 1:
            return f"{'сьогодні' if off == 0 else 'завтра'} {at} {day[0]}"
        date = (now + timedelta(days=off)).strftime("%d.%m")  # дата, щоб не плутати «цю» й «наступну» суботу
        return f"{DAYS_NEXT[d] if off == 7 else DAYS_ACC[d]}, {date}, {at} {day[0]}"
    return None


def closed_message(hours: dict, now) -> str | None:
    if is_open(hours, now):
        return None
    nxt = next_open(hours, now)
    return f"Зараз ми зачинені. Відкриємося {nxt}." if nxt else "Зараз ми зачинені."


def lines(hours: dict) -> list[str]:
    """Стислий опис для футера: «пн–чт 11:00–22:00 · пт–сб 11:00–23:30 · нд вихідний»."""
    if not hours:
        return []
    txt = [("вихідний" if not hours.get(str(d)) else f"{hours[str(d)][0]}–{hours[str(d)][1]}") for d in range(7)]
    out, i = [], 0
    while i < 7:
        j = i
        while j + 1 < 7 and txt[j + 1] == txt[i]:
            j += 1
        out.append(f"{DAYS[i] if i == j else DAYS[i] + '–' + DAYS[j]} {txt[i]}")
        i = j + 1
    return out


def parse_form(form) -> tuple[dict, list[str]]:
    """З полів closed_N / open_N / close_N збирає {день: [відкриття, закриття] | None}."""
    hours, missing, errors = {}, [], []
    for d in range(7):
        o, c = str(form.get(f"open_{d}") or "").strip(), str(form.get(f"close_{d}") or "").strip()
        if form.get(f"closed_{d}") == "on":
            hours[str(d)] = None
        elif o or c:
            if TIME_RE.match(o) and TIME_RE.match(c):
                hours[str(d)] = [o, c]
            else:
                errors.append(f"{DAYS[d]}: невірний час")
        else:
            missing.append(DAYS[d])
    if not hours and not errors:
        return {}, []  # нічого не задано: години не обмежують
    if missing:
        errors.append("Заповніть час або позначте вихідним: " + ", ".join(missing))
    return hours, errors
