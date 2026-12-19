import logging
import re

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import config
from .cart import get_cart, save_cart
from .db import get_db
from .models import Category, Dish, Order, OrderItem
from .notify import notify
from .security import RateLimiter, client_ip, csrf_form, safe_next
from .templating import render

log = logging.getLogger("sushibar")
router = APIRouter()
checkout_limiter = RateLimiter(5, 600, "checkout")
PHONE_RE = re.compile(r"^[+0-9 ()\-]{6,25}$")
CLIENT_STATUS = {"new": "Принят", "cooking": "Готовится", "delivered": "Доставлен", "cancelled": "Отменён"}
STEPS = ["new", "cooking", "delivered"]


def cart_lines(request: Request, db: Session):
    cart = get_cart(request)
    if not cart:
        return []
    dishes = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(cart), Dish.published))}
    return [(dishes[i], q) for i, q in cart.items() if i in dishes]


@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    cats = db.scalars(select(Category).options(selectinload(Category.dishes)).order_by(Category.name)).all()
    groups = [(c, sorted((d for d in c.dishes if d.published), key=lambda d: d.id)) for c in cats]
    return render(request, "home.html", groups=[(c, ds) for c, ds in groups if ds])


@router.get("/media/{dish_id}")
def media(dish_id: int, db: Session = Depends(get_db)):
    d = db.get(Dish, dish_id)
    if not d or not d.photo:
        raise HTTPException(404)
    return Response(d.photo, media_type=d.photo_type,
                    headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.get("/cart", response_class=HTMLResponse)
def cart_page(request: Request, db: Session = Depends(get_db)):
    lines = cart_lines(request, db)
    total = sum(d.price * q for d, q in lines)
    return render(request, "cart.html", lines=lines, total=total, cart_count=sum(q for _, q in lines))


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
        if d and d.published:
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
def checkout_page(request: Request, db: Session = Depends(get_db)):
    lines = cart_lines(request, db)
    if not lines:
        return RedirectResponse("/cart", 303)
    return render(request, "checkout.html", lines=lines, total=sum(d.price * q for d, q in lines), v={}, errors={})


@router.post("/checkout")
async def checkout(request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    checkout_limiter.check(client_ip(request))
    form = await csrf_form(request)
    if form.get("website"):  # приманка для ботів: людина це поле не бачить
        return RedirectResponse("/thanks", 303)
    lines = cart_lines(request, db)
    if not lines:
        return RedirectResponse("/cart", 303)
    v = {k: str(form.get(k) or "").strip() for k in ("name", "phone", "address", "comment")}
    errors = {}
    if not 2 <= len(v["name"]) <= 120:
        errors["name"] = "Укажите имя (от 2 символов)."
    if not PHONE_RE.match(v["phone"]):
        errors["phone"] = "Укажите телефон, например +48 123 456 789."
    if not 3 <= len(v["address"]) <= 300:
        errors["address"] = "Укажите адрес доставки."
    if len(v["comment"]) > 500:
        errors["comment"] = "Комментарий не длиннее 500 символов."
    total = sum(d.price * q for d, q in lines)
    if errors:
        return render(request, "checkout.html", 422, lines=lines, total=total, v=v, errors=errors)
    order = Order(**v, total=total, items=[OrderItem(dish_name=d.name, price=d.price, qty=q) for d, q in lines])
    db.add(order)
    db.commit()
    log.info("order created id=%s total=%g positions=%d", order.id, total, len(lines))
    save_cart(request, {})
    request.session["orders"] = ([order.token] + request.session.get("orders", []))[:10]
    items = "\n".join(f"- {i.dish_name} x {i.qty}" for i in order.items)
    background.add_task(notify, f"Новый заказ #{order.id}\n{v['name']}, {v['phone']}\n{v['address']}\n{items}\n"
                                f"Итого: {total:g} zł" + (f"\nКомментарий: {v['comment']}" if v["comment"] else ""))
    return RedirectResponse(f"/order/{order.token}", 303)


@router.get("/thanks", response_class=HTMLResponse)
def thanks(request: Request):
    return render(request, "thanks.html")


@router.get("/order/{token}", response_class=HTMLResponse)
def order_status(token: str, request: Request, db: Session = Depends(get_db)):
    o = db.scalar(select(Order).options(selectinload(Order.items)).where(Order.token == token))
    if not o:
        raise HTTPException(404)
    resp = render(request, "order.html", order=o, labels=CLIENT_STATUS, steps=STEPS)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@router.get("/orders", response_class=HTMLResponse)
def my_orders(request: Request, db: Session = Depends(get_db)):
    tokens = request.session.get("orders", [])
    orders = db.scalars(select(Order).where(Order.token.in_(tokens)).order_by(Order.id.desc())).all() if tokens else []
    resp = render(request, "orders.html", orders=orders, labels=CLIENT_STATUS)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    out = "User-agent: *\nDisallow: /admin\nDisallow: /cart\nDisallow: /checkout\nDisallow: /order\n"
    return out + (f"Sitemap: {config.SITE_URL}/sitemap.xml\n" if config.SITE_URL else "")


@router.get("/sitemap.xml")
def sitemap():
    if not config.SITE_URL:
        raise HTTPException(404)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{config.SITE_URL}/</loc></url></urlset>'
    return Response(xml, media_type="application/xml")
