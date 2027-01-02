import hmac
import json
import logging
import math
import re
import time
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from . import config
from . import settings as site_settings
from .banners import KINDS, parse_form as parse_banner
from .db import get_db
from .hours import DAYS, parse_form
from .images import process_photo
from .models import Banner, Category, Dish, Order
from .ordering import move
from .phones import norm_phone
from .security import RateLimiter, client_ip, csrf_form, require_admin, safe_next
from .templating import render

log = logging.getLogger("sushibar")
public = APIRouter(prefix="/admin")
router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])
login_limiter = RateLimiter(5, 900, "admin-login")
MAX_PHOTO = 5_000_000
STATUSES = {"new": "Нове", "cooking": "Готується", "delivered": "Доставлено / видано", "cancelled": "Скасовано"}
ACTIVE = ("new", "cooking")
ARCHIVE = ("delivered", "cancelled")
PER_PAGE = 50
SORTS = {"date": Order.created_at, "name": Order.name, "total": Order.total}


def sniff(data: bytes) -> str | None:
    """Тип зображення за вмістом, а не за заголовком від клієнта. SVG навмисно не дозволено."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


async def read_photo(f, max_side: int = 1000):
    if not isinstance(f, UploadFile) or not f.filename:
        return None
    data = await f.read(MAX_PHOTO + 1)  # зайвого не читаємо в пам'ять
    if len(data) > MAX_PHOTO:
        raise ValueError(f"Файл «{f.filename}» більший за 5 МБ")
    if not sniff(data):
        raise ValueError(f"Файл «{f.filename}»: дозволені лише JPEG, PNG, WebP, GIF")
    try:
        return await run_in_threadpool(process_photo, data, max_side)
    except ValueError:
        raise ValueError(f"Файл «{f.filename}»: не вдалося прочитати зображення")


def get_category(db: Session, name: str) -> Category:
    cat = db.scalar(select(Category).where(Category.name == name))
    if cat:
        return cat
    last = db.scalar(select(func.max(Category.position)))
    return Category(name=name, position=(last or 0) + 1)  # нова категорія стає останньою


def next_dish_position(db: Session, cat: Category) -> int:
    """Нова страва потрапляє в кінець своєї категорії."""
    if cat.id is None:
        return 0
    return (db.scalar(select(func.max(Dish.position)).where(Dish.category_id == cat.id)) or 0) + 1


def cat_names(db: Session):
    return db.scalars(select(Category.name).order_by(Category.name)).all()


def parse_dish(form):
    v = {k: str(form.get(k) or "").strip() for k in ("category", "name", "description", "ingredients", "allergens")}
    v["published"] = form.get("published") == "on"
    errors = []
    try:
        v["price"] = float(str(form.get("price") or "0").replace(",", "."))
        if not math.isfinite(v["price"]) or v["price"] < 0:
            raise ValueError
    except ValueError:
        v["price"] = 0
        errors.append("Невірна ціна")
    if not v["category"] or not v["name"]:
        errors.append("Категорія і назва обов'язкові")
    if len(v["category"]) > 80 or len(v["name"]) > 120 or len(v["allergens"]) > 200:
        errors.append("Занадто довга назва чи категорія")
    return v, errors


# ---------- вхід ----------
@public.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return render(request, "admin/login.html", error=False)


@public.post("/login")
async def login(request: Request):
    login_limiter.check(client_ip(request))
    form = await csrf_form(request)
    if hmac.compare_digest(str(form.get("password") or "").encode(), config.ADMIN_PASSWORD.encode()):
        # сесію не очищаємо: вона лишається підписаним cookie без серверного ідентифікатора, тож підміняти нічого,
        # а кошик і CSRF-токен відкритих вкладок лишаються робочими
        request.session["admin"] = True
        request.session["admin_at"] = int(time.time())
        log.info("admin login ok ip=%s", client_ip(request))
        return RedirectResponse("/admin", 303)
    log.warning("admin login failed ip=%s", client_ip(request))
    return render(request, "admin/login.html", 401, error=True)


# ---------- панель ----------
@router.post("/logout")
async def logout(request: Request):
    await csrf_form(request)
    request.session.pop("admin", None)
    request.session.pop("admin_at", None)
    return RedirectResponse("/", 303)


@router.get("", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    dishes = db.scalars(select(Dish).options(selectinload(Dish.category)).order_by(Dish.id.desc())).all()
    return render(request, "admin/dashboard.html", dishes=dishes)


@router.get("/dish/new", response_class=HTMLResponse)
def dish_new(request: Request, db: Session = Depends(get_db)):
    return render(request, "admin/dish_form.html", dish=None, v={"published": True, "price": 0}, errors=[], cats=cat_names(db))


@router.post("/dish")
async def dish_create(request: Request, db: Session = Depends(get_db)):
    form = await csrf_form(request)
    v, errors = parse_dish(form)
    photo = None
    try:
        photo = await read_photo(form.get("photo"))
    except ValueError as e:
        errors.append(str(e))
    if errors:
        return render(request, "admin/dish_form.html", 422, dish=None, v=v, errors=errors, cats=cat_names(db))
    data, ctype = photo or (None, None)
    cat = get_category(db, v["category"])
    db.add(Dish(category=cat, position=next_dish_position(db, cat), name=v["name"], description=v["description"],
                ingredients=v["ingredients"], allergens=v["allergens"], price=v["price"], published=v["published"],
                photo=data, photo_type=ctype, has_photo=data is not None))
    db.commit()
    return RedirectResponse("/admin", 303)


@router.get("/dish/{dish_id}", response_class=HTMLResponse)
def dish_edit(dish_id: int, request: Request, db: Session = Depends(get_db)):
    d = db.get(Dish, dish_id) or _404()
    v = dict(category=d.category.name, name=d.name, description=d.description, ingredients=d.ingredients, allergens=d.allergens,
             price=d.price, published=d.published)
    return render(request, "admin/dish_form.html", dish=d, v=v, errors=[], cats=cat_names(db))


@router.post("/dish/{dish_id}")
async def dish_update(dish_id: int, request: Request, db: Session = Depends(get_db)):
    d = db.get(Dish, dish_id) or _404()
    form = await csrf_form(request)
    v, errors = parse_dish(form)
    photo = None
    try:
        photo = await read_photo(form.get("photo"))
    except ValueError as e:
        errors.append(str(e))
    if errors:
        return render(request, "admin/dish_form.html", 422, dish=d, v=v, errors=errors, cats=cat_names(db))
    new_cat = get_category(db, v["category"])
    if new_cat is not d.category:  # перенесли в іншу категорію: страва йде в її кінець
        d.position = next_dish_position(db, new_cat)
    d.category = new_cat
    d.name, d.description, d.ingredients = v["name"], v["description"], v["ingredients"]
    d.allergens = v["allergens"]
    d.price, d.published = v["price"], v["published"]
    if photo:
        d.photo, d.photo_type = photo
        d.has_photo = True
    db.commit()
    return RedirectResponse("/admin", 303)


@router.post("/dish/{dish_id}/delete")
async def dish_delete(dish_id: int, request: Request, db: Session = Depends(get_db)):
    form = await csrf_form(request)
    d = db.get(Dish, dish_id) or _404()
    if form.get("confirm") == "on":
        db.delete(d)
        db.commit()
        log.info("dish deleted id=%s", dish_id)
        return RedirectResponse("/admin", 303)
    return RedirectResponse(f"/admin/dish/{dish_id}", 303)


@router.get("/bulk", response_class=HTMLResponse)
def bulk_page(request: Request, db: Session = Depends(get_db)):
    return render(request, "admin/bulk.html", errors=[], cats=cat_names(db))


@router.post("/bulk")
async def bulk(request: Request, db: Session = Depends(get_db)):
    form = await csrf_form(request)
    name = str(form.get("category") or "").strip()
    files = form.getlist("files")[:50]
    show, errors, created = form.get("published") == "on", [], 0
    if not name or len(name) > 80:
        errors.append("Вкажіть категорію (до 80 символів)")
    if errors:
        return render(request, "admin/bulk.html", 422, errors=errors, cats=cat_names(db))
    cat = get_category(db, name)
    pos = next_dish_position(db, cat)
    for f in files:
        try:
            photo = await read_photo(f)
        except ValueError as e:
            errors.append(str(e))
            continue
        if photo:
            stem = f.filename.rsplit(".", 1)[0].replace("_", " ").strip()[:120] or "Без назви"
            db.add(Dish(category=cat, position=pos, name=stem, published=show, photo=photo[0], photo_type=photo[1], has_photo=True))
            pos += 1
            created += 1
    db.commit()
    if errors:
        return render(request, "admin/bulk.html", 422, errors=[f"Створено: {created}."] + errors, cats=cat_names(db))
    return RedirectResponse("/admin", 303)


@router.get("/orders", response_class=HTMLResponse)
def orders_page(request: Request, db: Session = Depends(get_db), tab: str = "active", q: str = "",
                sort: str = "date", dir: str = "", page: int = 1):
    tab = "archive" if tab == "archive" else "active"
    q, page = q.strip()[:80], max(page, 1)
    sort = sort if sort in SORTS else "date"
    # активні: старіші першими (кухня виконує по черзі), архів: новіші першими
    direction = dir if dir in ("asc", "desc") else ("desc" if tab == "archive" else "asc")

    stmt = select(Order).where(Order.status.in_(ARCHIVE if tab == "archive" else ACTIVE))
    if q:
        norm = func.replace(func.replace(func.replace(func.replace(Order.phone, " ", ""), "-", ""), "(", ""), ")", "")
        cond = [Order.name.contains(q, autoescape=True)]
        digits = re.sub(r"\D", "", q)
        if len(digits) >= 3:
            cond.append(norm.contains(digits, autoescape=True))
        if q.isdigit():
            cond.append(Order.id == int(q))
        stmt = stmt.where(or_(*cond))

    found = db.scalar(select(func.count()).select_from(stmt.subquery()))
    pages = max(math.ceil(found / PER_PAGE), 1)
    page = min(page, pages)
    col = SORTS[sort]
    tie = Order.id.desc() if direction == "desc" else Order.id.asc()
    orders = db.scalars(stmt.options(selectinload(Order.items))
                        .order_by(col.desc() if direction == "desc" else col.asc(), tie)
                        .offset((page - 1) * PER_PAGE).limit(PER_PAGE)).all()
    counts = {
        "active": db.scalar(select(func.count()).select_from(Order).where(Order.status.in_(ACTIVE))),
        "archive": db.scalar(select(func.count()).select_from(Order).where(Order.status.in_(ARCHIVE))),
    }

    def link(**over):
        params = {"tab": tab, "q": q, "sort": sort, "dir": direction, "page": 1, **over}
        return "/admin/orders?" + urlencode({k: v for k, v in params.items() if v not in ("", None)})

    def sort_link(key):
        flip = "asc" if (sort == key and direction == "desc") else "desc"
        return link(sort=key, dir=flip if sort == key else ("asc" if key == "name" else "desc"))

    def arrow(key):
        return (" ▲" if direction == "asc" else " ▼") if sort == key else ""

    return render(request, "admin/orders.html", orders=orders, statuses=STATUSES, tab=tab, q=q, page=page,
                  pages=pages, found=found, counts=counts, link=link, sort_link=sort_link, arrow=arrow,
                  tab_link=lambda t: f"/admin/orders?tab={t}", current=link(page=page))


@router.get("/menu-order", response_class=HTMLResponse)
def menu_order_page(request: Request, db: Session = Depends(get_db)):
    cats = db.scalars(select(Category).options(selectinload(Category.dishes))
                      .order_by(Category.position, Category.name)).all()
    groups = [(c, sorted(c.dishes, key=lambda d: (d.position, d.id))) for c in cats]
    return render(request, "admin/menu_order.html", groups=groups)


@router.post("/move/{kind}/{item_id}/{direction}")
async def move_item(kind: str, item_id: int, direction: str, request: Request, db: Session = Depends(get_db)):
    await csrf_form(request)
    if kind not in ("category", "dish") or direction not in ("up", "down"):
        raise HTTPException(404)
    if kind == "category":
        items = list(db.scalars(select(Category).order_by(Category.position, Category.name)))
        anchor = f"cat-{item_id}"
    else:
        d = db.get(Dish, item_id) or _404()
        items = list(db.scalars(select(Dish).where(Dish.category_id == d.category_id).order_by(Dish.position, Dish.id)))
        anchor = f"cat-{d.category_id}"
    if not move(items, item_id, direction):
        raise HTTPException(404)
    db.commit()
    return RedirectResponse(f"/admin/menu-order#{anchor}", 303)


@router.get("/banners", response_class=HTMLResponse)
def banners_page(request: Request, db: Session = Depends(get_db)):
    banners = db.scalars(select(Banner).order_by(Banner.kind, Banner.position, Banner.id)).all()
    return render(request, "admin/banners.html", banners=banners, kinds=KINDS)


@router.get("/banner/new", response_class=HTMLResponse)
def banner_new(request: Request, kind: str = "promo"):
    v = {"kind": kind if kind in KINDS else "promo", "published": True, "position": 0}
    return render(request, "admin/banner_form.html", banner=None, v=v, errors=[], kinds=KINDS)


@router.post("/banner")
async def banner_create(request: Request, db: Session = Depends(get_db)):
    form = await csrf_form(request)
    v, errors = parse_banner(form)
    image = None
    try:
        image = await read_photo(form.get("image"), max_side=1600)
    except ValueError as e:
        errors.append(str(e))
    if errors:
        return render(request, "admin/banner_form.html", 422, banner=None, v=v, errors=errors, kinds=KINDS)
    data, ctype = image or (None, None)
    b = Banner(**v, image=data, image_type=ctype, has_image=data is not None)
    db.add(b)
    db.commit()
    log.info("banner created id=%s kind=%s", b.id, b.kind)
    return RedirectResponse("/admin/banners", 303)


@router.get("/banner/{banner_id}", response_class=HTMLResponse)
def banner_edit(banner_id: int, request: Request, db: Session = Depends(get_db)):
    b = db.get(Banner, banner_id) or _404()
    v = {k: getattr(b, k) for k in ("kind", "title", "text", "button_text", "link", "position", "published")}
    return render(request, "admin/banner_form.html", banner=b, v=v, errors=[], kinds=KINDS)


@router.post("/banner/{banner_id}")
async def banner_update(banner_id: int, request: Request, db: Session = Depends(get_db)):
    b = db.get(Banner, banner_id) or _404()
    form = await csrf_form(request)
    v, errors = parse_banner(form)
    image = None
    try:
        image = await read_photo(form.get("image"), max_side=1600)
    except ValueError as e:
        errors.append(str(e))
    if errors:
        return render(request, "admin/banner_form.html", 422, banner=b, v=v, errors=errors, kinds=KINDS)
    for k, val in v.items():
        setattr(b, k, val)
    if image:
        b.image, b.image_type = image
        b.has_image, b.version = True, b.version + 1
    elif form.get("remove_image") == "on" and b.has_image:
        b.image, b.image_type, b.has_image, b.version = None, None, False, b.version + 1
    db.commit()
    log.info("banner updated id=%s", b.id)
    return RedirectResponse("/admin/banners", 303)


@router.post("/banner/{banner_id}/delete")
async def banner_delete(banner_id: int, request: Request, db: Session = Depends(get_db)):
    form = await csrf_form(request)
    b = db.get(Banner, banner_id) or _404()
    if form.get("confirm") == "on":
        db.delete(b)
        db.commit()
        log.info("banner deleted id=%s", banner_id)
        return RedirectResponse("/admin/banners", 303)
    return RedirectResponse(f"/admin/banner/{banner_id}", 303)


@router.get("/clients", response_class=HTMLResponse)
def clients_page(request: Request, db: Session = Depends(get_db), q: str = "", sort: str = "last",
                 dir: str = "", page: int = 1):
    q, page = q.strip()[:80], max(page, 1)
    sort = sort if sort in ("last", "orders", "total", "name") else "last"
    direction = dir if dir in ("asc", "desc") else ("asc" if sort == "name" else "desc")

    clients: dict[str, dict] = {}
    rows = db.execute(select(Order.name, Order.phone, Order.total, Order.created_at)
                      .where(Order.status != "cancelled", Order.phone != "").order_by(Order.id))
    for r in rows:  # від старих до нових: ім'я й телефон беремо з останнього замовлення
        key = norm_phone(r.phone)
        cl = clients.setdefault(key, {"key": key, "orders": 0, "total": 0.0})
        cl.update(name=r.name, phone=r.phone, last=r.created_at)
        cl["orders"] += 1
        cl["total"] += r.total
    items = list(clients.values())
    if q:
        needle, digits = q.casefold(), re.sub(r"\D", "", q)
        items = [cl for cl in items if needle in cl["name"].casefold() or (len(digits) >= 3 and digits in cl["key"])]
    sort_key = {"last": lambda cl: cl["last"], "orders": lambda cl: cl["orders"],
                "total": lambda cl: cl["total"], "name": lambda cl: cl["name"].casefold()}[sort]
    items.sort(key=sort_key, reverse=direction == "desc")

    found = len(items)
    pages = max(math.ceil(found / PER_PAGE), 1)
    page = min(page, pages)
    items = items[(page - 1) * PER_PAGE: page * PER_PAGE]

    def link(**over):
        params = {"q": q, "sort": sort, "dir": direction, "page": 1, **over}
        return "/admin/clients?" + urlencode({k: v for k, v in params.items() if v not in ("", None)})

    def sort_link(key):
        flip = "asc" if (sort == key and direction == "desc") else "desc"
        return link(sort=key, dir=flip if sort == key else ("asc" if key == "name" else "desc"))

    def arrow(key):
        return (" ▲" if direction == "asc" else " ▼") if sort == key else ""

    return render(request, "admin/clients.html", clients=items, q=q, page=page, pages=pages, found=found,
                  link=link, sort_link=sort_link, arrow=arrow)


@router.get("/clients/{key}", response_class=HTMLResponse)
def client_page(key: str, request: Request, db: Session = Depends(get_db)):
    if not key.isdigit():
        raise HTTPException(404)
    ids = [r.id for r in db.execute(select(Order.id, Order.phone)) if norm_phone(r.phone) == key]
    if not ids:
        raise HTTPException(404)
    orders = db.scalars(select(Order).where(Order.id.in_(ids)).options(selectinload(Order.items))
                        .order_by(Order.id.desc())).all()
    valid = [o for o in orders if o.status != "cancelled"]
    stats = {"orders": len(valid), "total": sum(o.total for o in valid),
             "first": orders[-1].created_at, "last": orders[0].created_at}
    return render(request, "admin/client.html", orders=orders, stats=stats, statuses=STATUSES,
                  names=list(dict.fromkeys(o.name for o in orders)), phone=orders[0].phone,
                  address=next((o.address for o in orders if o.address), ""))


DAYS_UK = ["Понеділок", "Вівторок", "Середа", "Четвер", "П'ятниця", "Субота", "Неділя"]


def day_rows(source) -> list[dict]:
    """Рядки таблиці годин: з форми (після помилки) або зі збережених налаштувань."""
    rows = []
    for d in range(7):
        if hasattr(source, "getlist"):
            rows.append({"name": DAYS_UK[d], "i": d, "closed": source.get(f"closed_{d}") == "on",
                         "open": source.get(f"open_{d}") or "", "close": source.get(f"close_{d}") or ""})
        else:
            day = source.get(str(d))
            rows.append({"name": DAYS_UK[d], "i": d, "closed": str(d) in source and not day,
                         "open": day[0] if day else "", "close": day[1] if day else ""})
    return rows


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, saved: int = 0):
    cfg = site_settings.load()
    return render(request, "admin/settings.html", cfg=cfg, rows=day_rows(cfg["hours"]), errors=[], saved=bool(saved),
                  tz=config.TIMEZONE, now=site_settings.now().strftime("%H:%M"))


@router.post("/settings")
async def settings_save(request: Request, db: Session = Depends(get_db)):
    form = await csrf_form(request)
    errors, nums = [], {}
    for key, label in (("min_order", "Мінімальна сума"), ("delivery_fee", "Вартість доставки"),
                       ("free_from", "Безкоштовна доставка від")):
        try:
            nums[key] = float(str(form.get(key) or "0").replace(",", "."))
            if not math.isfinite(nums[key]) or nums[key] < 0:
                raise ValueError
        except ValueError:
            nums[key] = 0
            errors.append(f"{label}: невірне число")
    hours, hour_errors = parse_form(form)
    errors += hour_errors
    texts = {k: str(form.get(k) or "").strip()
             for k in ("seller_name", "seller_tax_id", "seller_address", "seller_email", "retention")}
    if any(len(t) > 200 for t in texts.values()):
        errors.append("Текстові поля не довші за 200 символів")
    if texts["seller_email"] and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", texts["seller_email"]):
        errors.append("Невірна електронна пошта")
    seller = {"name": texts["seller_name"], "tax_id": texts["seller_tax_id"],
              "address": texts["seller_address"], "email": texts["seller_email"]}
    if errors:
        cfg = {**nums, "hours": hours, "seller": seller, "retention": texts["retention"]}
        return render(request, "admin/settings.html", 422, cfg=cfg, rows=day_rows(form), errors=errors, saved=False,
                      tz=config.TIMEZONE, now=site_settings.now().strftime("%H:%M"))
    site_settings.save(db, {**{k: f"{v:g}" for k, v in nums.items()}, "hours": json.dumps(hours), **texts})
    log.info("settings saved")
    return RedirectResponse("/admin/settings?saved=1", 303)


@router.post("/orders/{order_id}/status")
async def order_status(order_id: int, request: Request, db: Session = Depends(get_db)):
    form = await csrf_form(request)
    o = db.get(Order, order_id) or _404()
    if form.get("status") in STATUSES:
        o.status = form["status"]
        db.commit()
        log.info("order status id=%s -> %s", o.id, o.status)
    return RedirectResponse(safe_next(form.get("next"), "/admin/orders"), 303)


def _404():
    raise HTTPException(404)
