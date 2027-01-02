import logging
import re
import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from . import config, settings
from .cart import get_cart, save_cart
from .db import get_db
from .models import Banner, Category, Dish, Order, OrderItem
from .notify import notify
from .phones import norm_phone
from .payments import DEFAULT as DEFAULT_PAYMENT, PAYMENTS, is_available, label as pay_label
from .security import RateLimiter, client_ip, csrf_form, safe_next
from .templating import render

log = logging.getLogger("sushibar")
router = APIRouter()
checkout_limiter = RateLimiter(5, 600, "checkout")
find_limiter = RateLimiter(10, 600, "find-order")
PHONE_RE = re.compile(r"^[+0-9 ()\-]{6,25}$")
CLIENT_STATUS = {"new": "Прийнято", "cooking": "Готується", "delivered": "Доставлено", "cancelled": "Скасовано"}
CLIENT_STATUS_PICKUP = {**CLIENT_STATUS, "delivered": "Видано"}
STEPS = ["new", "cooking", "delivered"]
LEGAL_DATE = "19.12.2026"  # змінюйте при редагуванні юридичних текстів


def cart_lines(request: Request, db: Session):
    cart = get_cart(request)
    if not cart:
        return []
    dishes = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(cart), Dish.published))}
    return [(dishes[i], q) for i, q in cart.items() if i in dishes]


def pricing(request: Request, db: Session, mode: str = "delivery") -> dict:
    """Усе, що потрібно корзині й оформленню: позиції, доставка, підсумок, причина блокування."""
    cfg = settings.load()
    mode = "pickup" if mode == "pickup" else "delivery"
    lines = cart_lines(request, db)
    subtotal = sum(d.price * q for d, q in lines)
    fee = settings.delivery_cost(cfg, subtotal) if lines and mode == "delivery" else 0.0
    return dict(
        lines=lines, subtotal=subtotal, fee=fee, total=subtotal + fee, mode=mode,
        has_fee=cfg["delivery_fee"] > 0 and mode == "delivery",
        blocker=settings.order_blocker(cfg, subtotal, mode == "delivery") if lines else None,
        blocker_pickup=settings.order_blocker(cfg, subtotal, False) if lines else None,
        free_hint=(cfg["free_from"] - subtotal) if fee > 0 and cfg["free_from"] > subtotal else 0,
        cart_count=sum(q for _, q in lines),
    )


@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    cats = db.scalars(select(Category).options(selectinload(Category.dishes)).order_by(Category.position, Category.name)).all()
    groups = [(c, sorted((d for d in c.dishes if d.published), key=lambda d: (d.position, d.id))) for c in cats]
    banners = db.scalars(select(Banner).where(Banner.published).order_by(Banner.position, Banner.id)).all()
    return render(request, "home.html", groups=[(c, ds) for c, ds in groups if ds],
                  hero=next((b for b in banners if b.kind == "hero"), None),
                  about=next((b for b in banners if b.kind == "about"), None),
                  promos=[b for b in banners if b.kind == "promo"])


@router.get("/media/{dish_id}")
def media(dish_id: int, db: Session = Depends(get_db)):
    d = db.get(Dish, dish_id)
    if not d or not d.photo:
        raise HTTPException(404)
    return Response(d.photo, media_type=d.photo_type,
                    headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.get("/banner-media/{banner_id}")
def banner_media(banner_id: int, db: Session = Depends(get_db)):
    b = db.get(Banner, banner_id)
    if not b or not b.image:
        raise HTTPException(404)
    return Response(b.image, media_type=b.image_type,
                    headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.get("/cart", response_class=HTMLResponse)
def cart_page(request: Request, db: Session = Depends(get_db)):
    return render(request, "cart.html", **pricing(request, db))


@router.post("/cart/clear")
async def cart_clear(request: Request):
    await csrf_form(request)
    save_cart(request, {})
    return RedirectResponse("/cart", 303)


@router.post("/cart/{dish_id}/{action}")
async def cart_action(dish_id: int, action: str, request: Request, db: Session = Depends(get_db)):
    form = await csrf_form(request)
    cart = get_cart(request)
    if action == "add":
        d = db.get(Dish, dish_id)
        if d and d.published and (dish_id in cart or len(cart) < 40):  # cookie обмежене, тож позицій не більше 40
            cart[dish_id] = min(cart.get(dish_id, 0) + 1, 99)
    elif action == "inc" and dish_id in cart:
        cart[dish_id] = min(cart[dish_id] + 1, 99)
    elif action == "dec" and dish_id in cart:
        cart[dish_id] -= 1
        if cart[dish_id] <= 0:
            del cart[dish_id]
    elif action == "remove":
        cart.pop(dish_id, None)
    else:
        raise HTTPException(404)
    save_cart(request, cart)
    return RedirectResponse(safe_next(form.get("next"), "/" if action == "add" else "/cart"), 303)


@router.get("/checkout", response_class=HTMLResponse)
def checkout_page(request: Request, db: Session = Depends(get_db), mode: str = "delivery"):
    p = pricing(request, db, mode)
    if not p["lines"]:
        return RedirectResponse("/cart", 303)
    return render(request, "checkout.html", **p, v={}, errors={}, payments=PAYMENTS, payment=DEFAULT_PAYMENT,
                  order_key=secrets.token_urlsafe(16))


@router.post("/checkout")
async def checkout(request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    checkout_limiter.check(client_ip(request))
    form = await csrf_form(request)
    if form.get("website"):  # приманка для ботів: людина це поле не бачить
        return RedirectResponse("/thanks", 303)
    order_key = str(form.get("order_key") or "")[:40]
    if order_key:  # повторна відправка тієї самої форми не створює друге замовлення
        existing = db.scalar(select(Order).where(Order.idempotency_key == order_key))
        if existing and existing.token in request.session.get("orders", []):
            return RedirectResponse(f"/order/{existing.token}", 303)
    fulfillment = "pickup" if form.get("fulfillment") == "pickup" else "delivery"
    p = pricing(request, db, fulfillment)
    if not p["lines"]:
        return RedirectResponse("/cart", 303)
    v = {k: str(form.get(k) or "").strip() for k in ("name", "phone", "address", "comment")}
    errors = {}
    if not 2 <= len(v["name"]) <= 120:
        errors["name"] = "Вкажіть ім'я (від 2 символів)."
    if not PHONE_RE.match(v["phone"]) or not 10 <= len(norm_phone(v["phone"])) <= 15:
        errors["phone"] = "Вкажіть телефон, наприклад +380 50 123 45 67."
    if fulfillment == "pickup":
        v["address"] = ""
    elif not 3 <= len(v["address"]) <= 300:
        errors["address"] = "Вкажіть адресу доставки."
    if len(v["comment"]) > 500:
        errors["comment"] = "Коментар не довший за 500 символів."
    payment = str(form.get("payment") or "")
    if not is_available(payment):  # недоступний або підроблений спосіб оплати
        errors["payment"] = "Оберіть спосіб оплати."
    if form.get("accept_terms") != "on":
        errors["accept_terms"] = "Підтвердьте, що ознайомилися з умовами доставки й оплати."
    if form.get("accept_privacy") != "on":
        errors["accept_privacy"] = "Для оформлення замовлення потрібна згода на обробку персональних даних."
    if errors or p["blocker"]:  # блокування перевіряємо й тут: форму могли відкрити до закриття
        return render(request, "checkout.html", 422, **p, v=v, errors=errors, payments=PAYMENTS,
                      payment=payment if payment in PAYMENTS else DEFAULT_PAYMENT,
                      order_key=order_key or secrets.token_urlsafe(16))
    order = Order(**v, total=p["total"], delivery=p["fee"], payment=payment, fulfillment=fulfillment, idempotency_key=order_key or None,
                  items=[OrderItem(dish_name=d.name, price=d.price, qty=q) for d, q in p["lines"]])
    db.add(order)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Це замовлення вже оформлюється. Оновіть сторінку.")
    log.info("order created id=%s total=%g positions=%d", order.id, p["total"], len(p["lines"]))
    save_cart(request, {})
    request.session["orders"] = ([order.token] + request.session.get("orders", []))[:10]
    request.session["just_ordered"] = order.token  # одразу після замовлення сторінка показує анімоване нагадування
    items = "\n".join(f"- {i.dish_name} x {i.qty}" for i in order.items)
    where = v["address"] if fulfillment == "delivery" else "САМОВИВІЗ"
    text = f"Нове замовлення #{order.id}\n{v['name']}, {v['phone']}\n{where}\n{items}\n"
    text += f"Оплата: {pay_label(payment)}\n"
    if p["fee"]:
        text += f"Доставка: {p['fee']:g} грн\n"
    text += f"Разом: {p['total']:g} грн" + (f"\nКоментар: {v['comment']}" if v["comment"] else "")
    background.add_task(notify, text)
    return RedirectResponse(f"/order/{order.token}", 303)


@router.get("/thanks", response_class=HTMLResponse)
def thanks(request: Request):
    return render(request, "thanks.html")


@router.get("/order/{token}", response_class=HTMLResponse)
def order_status(token: str, request: Request, db: Session = Depends(get_db)):
    o = db.scalar(select(Order).options(selectinload(Order.items)).where(Order.token == token))
    if not o:
        raise HTTPException(404)
    fresh = request.session.get("just_ordered") == token
    if fresh:
        request.session.pop("just_ordered", None)  # лише перший показ: автооновлення сторінки не повторює анімацію
    resp = render(request, "order.html", order=o, labels=CLIENT_STATUS_PICKUP if o.fulfillment == "pickup" else CLIENT_STATUS,
                  steps=STEPS, fresh=fresh)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@router.get("/find-order", response_class=HTMLResponse)
def find_order_page(request: Request):
    return render(request, "find_order.html", v={}, error=None)


@router.post("/find-order")
async def find_order(request: Request, db: Session = Depends(get_db)):
    """Пошук свого замовлення за номером І телефоном (лише телефону чи лише номера замало: це чужі дані)."""
    find_limiter.check(client_ip(request))
    form = await csrf_form(request)
    number = re.sub(r"\D", "", str(form.get("number") or ""))[:9]
    raw_phone = str(form.get("phone") or "")
    phone = norm_phone(raw_phone)
    order = db.get(Order, int(number)) if number else None
    if order and len(phone) >= 7 and norm_phone(order.phone) == phone:
        others = [t for t in request.session.get("orders", []) if t != order.token]
        request.session["orders"] = ([order.token] + others)[:10]
        log.info("order lookup ok id=%s", order.id)
        return RedirectResponse(f"/order/{order.token}", 303)
    log.warning("order lookup failed ip=%s", client_ip(request))
    return render(request, "find_order.html", 422, v={"number": number, "phone": raw_phone[:30]},
                  error="Замовлення з таким номером і телефоном не знайдено. Перевірте дані й спробуйте ще раз.")


@router.get("/orders", response_class=HTMLResponse)
def my_orders(request: Request, db: Session = Depends(get_db)):
    tokens = request.session.get("orders", [])
    orders = db.scalars(select(Order).where(Order.token.in_(tokens)).order_by(Order.id.desc())).all() if tokens else []
    resp = render(request, "orders.html", orders=orders, labels=CLIENT_STATUS, labels_pickup=CLIENT_STATUS_PICKUP)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@router.get("/about", response_class=HTMLResponse)
def about_page(request: Request, db: Session = Depends(get_db)):
    about = db.scalar(select(Banner).where(Banner.kind == "about", Banner.published)
                      .order_by(Banner.position, Banner.id))
    return render(request, "about.html", about=about)


@router.get("/privacy", response_class=HTMLResponse)
def privacy(request: Request):
    return render(request, "legal/privacy.html", legal_date=LEGAL_DATE)


@router.get("/delivery", response_class=HTMLResponse)
def delivery(request: Request):
    return render(request, "legal/delivery.html", legal_date=LEGAL_DATE, payments=PAYMENTS)


@router.get("/allergens", response_class=HTMLResponse)
def allergens(request: Request):
    return render(request, "legal/allergens.html", legal_date=LEGAL_DATE)


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    out = "User-agent: *\nDisallow: /admin\nDisallow: /cart\nDisallow: /checkout\nDisallow: /order\nDisallow: /find-order\n"
    return out + (f"Sitemap: {config.SITE_URL}/sitemap.xml\n" if config.SITE_URL else "")


@router.get("/sitemap.xml")
def sitemap():
    if not config.SITE_URL:
        raise HTTPException(404)
    urls = "".join(f"<url><loc>{config.SITE_URL}{p}</loc></url>" for p in ("/", "/about", "/delivery", "/allergens", "/privacy"))
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return Response(xml, media_type="application/xml")
