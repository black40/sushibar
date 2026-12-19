import hmac
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from starlette.datastructures import UploadFile

from . import config
from .db import get_db
from .models import Category, Dish, Order
from .security import RateLimiter, client_ip, csrf_form, require_admin
from .templating import render

log = logging.getLogger("sushibar")
public = APIRouter(prefix="/admin")
router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])
login_limiter = RateLimiter(5, 900, "admin-login")
MAX_PHOTO = 5_000_000
STATUSES = {"new": "Нове", "cooking": "Готується", "delivered": "Доставлено", "cancelled": "Скасовано"}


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


async def read_photo(f):
    if not isinstance(f, UploadFile) or not f.filename:
        return None
    data = await f.read()
    if len(data) > MAX_PHOTO:
        raise ValueError(f"Файл «{f.filename}» більший за 5 МБ")
    kind = sniff(data)
    if not kind:
        raise ValueError(f"Файл «{f.filename}»: дозволені лише JPEG, PNG, WebP, GIF")
    return data, kind


def get_category(db: Session, name: str) -> Category:
    return db.scalar(select(Category).where(Category.name == name)) or Category(name=name)


def cat_names(db: Session):
    return db.scalars(select(Category.name).order_by(Category.name)).all()


def parse_dish(form):
    v = {k: str(form.get(k) or "").strip() for k in ("category", "name", "description", "ingredients")}
    v["published"] = form.get("published") == "on"
    errors = []
    try:
        v["price"] = float(str(form.get("price") or "0").replace(",", "."))
        if v["price"] < 0:
            raise ValueError
    except ValueError:
        v["price"] = 0
        errors.append("Невірна ціна")
    if not v["category"] or not v["name"]:
        errors.append("Категорія і назва обов'язкові")
    if len(v["category"]) > 80 or len(v["name"]) > 120:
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
        request.session.clear()
        request.session["admin"] = True
        log.info("admin login ok ip=%s", client_ip(request))
        return RedirectResponse("/admin", 303)
    log.warning("admin login failed ip=%s", client_ip(request))
    return render(request, "admin/login.html", 401, error=True)


# ---------- панель ----------
@router.post("/logout")
async def logout(request: Request):
    await csrf_form(request)
    request.session.clear()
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
    db.add(Dish(category=get_category(db, v["category"]), name=v["name"], description=v["description"],
                ingredients=v["ingredients"], price=v["price"], published=v["published"],
                photo=data, photo_type=ctype, has_photo=data is not None))
    db.commit()
    return RedirectResponse("/admin", 303)


@router.get("/dish/{dish_id}", response_class=HTMLResponse)
def dish_edit(dish_id: int, request: Request, db: Session = Depends(get_db)):
    d = db.get(Dish, dish_id) or _404()
    v = dict(category=d.category.name, name=d.name, description=d.description, ingredients=d.ingredients,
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
    d.category = get_category(db, v["category"])
    d.name, d.description, d.ingredients = v["name"], v["description"], v["ingredients"]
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
    for f in files:
        try:
            photo = await read_photo(f)
        except ValueError as e:
            errors.append(str(e))
            continue
        if photo:
            stem = f.filename.rsplit(".", 1)[0].replace("_", " ").strip()[:120] or "Без назви"
            db.add(Dish(category=cat, name=stem, published=show, photo=photo[0], photo_type=photo[1], has_photo=True))
            created += 1
    db.commit()
    if errors:
        return render(request, "admin/bulk.html", 422, errors=[f"Створено: {created}."] + errors, cats=cat_names(db))
    return RedirectResponse("/admin", 303)


@router.get("/orders", response_class=HTMLResponse)
def orders_page(request: Request, db: Session = Depends(get_db)):
    orders = db.scalars(select(Order).options(selectinload(Order.items)).order_by(Order.id.desc()).limit(200)).all()
    return render(request, "admin/orders.html", orders=orders, statuses=STATUSES)


@router.post("/orders/{order_id}/status")
async def order_status(order_id: int, request: Request, db: Session = Depends(get_db)):
    form = await csrf_form(request)
    o = db.get(Order, order_id) or _404()
    if form.get("status") in STATUSES:
        o.status = form["status"]
        db.commit()
        log.info("order status id=%s -> %s", o.id, o.status)
    return RedirectResponse("/admin/orders", 303)


def _404():
    raise HTTPException(404)
