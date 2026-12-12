import hmac
import re
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastui import FastUI, components as c, prebuilt_html
from fastui.components.display import DisplayLookup
from fastui.events import GoToEvent
from fastui.forms import FormFile, fastui_form
from pydantic import BaseModel, Field, SecretStr, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as StarletteUpload

from .auth import COOKIE, PASSWORD, NotAdmin, require_admin, token
from .db import BASE, Base, engine, get_db
from .models import Category, Dish

Base.metadata.create_all(engine)
app = FastAPI()
UI = dict(response_model=FastUI, response_model_exclude_none=True)
Photo = Annotated[UploadFile, FormFile(accept="image/*", max_size=5_000_000)]
TextArea = {"format": "textarea"}


def go(url: str):
    return [c.FireEvent(event=GoToEvent(url=url))]


def page(*body, brand_link=True):
    return [
        c.PageTitle(text="SushiBar"),
        c.Navbar(title="SushiBar", title_event=GoToEvent(url="/")),
        c.Page(components=list(body)),
    ]


async def read_photo(f):
    if not isinstance(f, StarletteUpload) or not f.filename:
        return None, None
    if not (f.content_type or "").startswith("image/"):
        raise HTTPException(422, "Потрібне зображення")
    return await f.read(), f.content_type


async def dish_form(request: Request):
    # Форму читаємо самі: fastui_form закриває файли ще до виклику обробника.
    form = await request.form()
    raw = {k: form.get(k) or "" for k in ("category", "name", "description", "ingredients")}
    raw["price"] = (form.get("price") or "0").replace(",", ".")
    raw["published"] = form.get("published") in ("on", "true", "True", "1")
    try:
        data = DishForm.model_validate(raw)
    except ValidationError as e:
        raise HTTPException(422, str(e))
    if not data.category.strip() or not data.name.strip():
        raise HTTPException(422, "Категорія і назва обов'язкові")
    return data, form.get("photo")


def category(db: Session, name: str) -> Category:
    name = name.strip()
    return db.scalar(select(Category).where(Category.name == name)) or Category(name=name)


@app.exception_handler(NotAdmin)
async def not_admin(_, __):
    return JSONResponse([c.FireEvent(event=GoToEvent(url="/admin/login")).model_dump(by_alias=True, exclude_none=True)])


# ---------- публічна частина ----------
def card(d: Dish):
    parts = []
    if d.has_photo:
        parts.append(c.Div(class_name="ratio ratio-4x3 mb-2", components=[
            c.Image(src=f"/media/{d.id}", alt=d.name, class_name="object-fit-cover rounded")]))
    parts.append(c.Heading(text=d.name, level=5))
    if d.description:
        parts.append(c.Paragraph(text=d.description))
    if d.ingredients:
        parts.append(c.Paragraph(text=f"Состав: {d.ingredients}", class_name="small text-body-secondary"))
    parts.append(c.Paragraph(text=f"{d.price:g} zł", class_name="price fw-bold fs-5 mb-0 mt-auto"))
    return c.Div(class_name="col", components=[c.Div(class_name="card h-100 p-3", components=parts)])


@app.get("/api/", **UI)
def home(db: Session = Depends(get_db)):
    cats = db.scalars(select(Category).order_by(Category.name)).all()
    body = []
    for cat in cats:
        shown = [d for d in cat.dishes if d.published]
        if shown:
            body += [c.Heading(text=cat.name, level=2, class_name="mt-5 mb-3"),
                     c.Div(components=[card(d) for d in shown], class_name="row row-cols-1 row-cols-sm-2 row-cols-lg-4 g-3")]
    return page(*(body or [c.Paragraph(text="Меню скоро появится.")]))


@app.get("/media/{dish_id}")
def media(dish_id: int, db: Session = Depends(get_db)):
    d = db.get(Dish, dish_id)
    if not d or not d.photo:
        raise HTTPException(404)
    return Response(d.photo, media_type=d.photo_type, headers={"Cache-Control": "public, max-age=3600"})


# ---------- вхід ----------
class LoginForm(BaseModel):
    password: SecretStr


@app.get("/api/admin/login", **UI)
def login_page(error: bool = False):
    body = [c.Heading(text="Вхід", level=2)]
    if error:
        body.append(c.Paragraph(text="Невірний пароль."))
    body.append(c.ModelForm(model=LoginForm, submit_url="/api/admin/login"))
    return page(*body)


@app.post("/api/admin/login", **UI)
async def login(form: Annotated[LoginForm, fastui_form(LoginForm)], response: Response):
    if not hmac.compare_digest(form.password.get_secret_value(), PASSWORD):
        return go("/admin/login?error=true")
    response.set_cookie(COOKIE, token(), httponly=True, samesite="lax", max_age=60 * 60 * 12)
    return go("/admin")


# ---------- адмін-панель ----------
router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])


class DishForm(BaseModel):
    category: str = Field(title="Категорія")
    name: str = Field(title="Назва")
    description: str = Field("", title="Опис", json_schema_extra=TextArea)
    ingredients: str = Field("", title="Склад", json_schema_extra=TextArea)
    price: float = Field(0, title="Ціна, zł", ge=0)
    published: bool = Field(True, title="Показувати на сайті")
    photo: Photo | None = Field(None, title="Фото")


class BulkForm(BaseModel):
    category: str = Field(title="Категорія")
    files: Annotated[list[UploadFile], FormFile(accept="image/*", max_size=5_000_000)] = Field(title="Фото")
    published: bool = Field(False, title="Показувати на сайті одразу")


class DeleteForm(BaseModel):
    confirm: bool = Field(False, title="Підтверджую видалення")


class Row(BaseModel):
    id: int
    name: str
    category: str
    price: float
    published: bool


@router.get("", **UI)
def dashboard(db: Session = Depends(get_db)):
    rows = [Row(id=d.id, name=d.name, category=d.category.name, price=d.price, published=d.published)
            for d in db.scalars(select(Dish).order_by(Dish.id.desc()))]
    btn = lambda text, url: c.Link(components=[c.Text(text=text)], on_click=GoToEvent(url=url), class_name="btn btn-danger me-2")
    return page(
        c.Heading(text="Адмін-панель", level=2),
        c.Div(components=[btn("Додати страву", "/admin/dish/new"), btn("Групове завантаження фото", "/admin/bulk")]),
        c.Table(data=rows, columns=[
            DisplayLookup(field="name", title="Назва", on_click=GoToEvent(url="/admin/dish/{id}")),
            DisplayLookup(field="category", title="Категорія"),
            DisplayLookup(field="price", title="Ціна"),
            DisplayLookup(field="published", title="На сайті"),
        ]) if rows else c.Paragraph(text="Поки що порожньо."),
    )


@router.get("/dish/new", **UI)
def new_page():
    return page(c.Heading(text="Нова страва", level=2),
                c.ModelForm(model=DishForm, submit_url="/api/admin/dish"))


@router.post("/dish", **UI)
async def create(request: Request, db: Session = Depends(get_db)):
    form, photo = await dish_form(request)
    data, ctype = await read_photo(photo)
    db.add(Dish(category=category(db, form.category), name=form.name, description=form.description,
                ingredients=form.ingredients, price=form.price, published=form.published,
                photo=data, photo_type=ctype, has_photo=data is not None))
    db.commit()
    return go("/admin")


@router.get("/dish/{dish_id}", **UI)
def edit_page(dish_id: int, db: Session = Depends(get_db)):
    d = db.get(Dish, dish_id) or _404()
    initial = dict(category=d.category.name, name=d.name, description=d.description,
                   ingredients=d.ingredients, price=d.price, published=d.published)
    return page(
        c.Heading(text=f"Редагування: {d.name}", level=2),
        c.ModelForm(model=DishForm, submit_url=f"/api/admin/dish/{d.id}", initial=initial),
        c.Heading(text="Видалити страву", level=4),
        c.ModelForm(model=DeleteForm, submit_url=f"/api/admin/dish/{d.id}/delete"),
    )


@router.post("/dish/{dish_id}", **UI)
async def update(dish_id: int, request: Request, db: Session = Depends(get_db)):
    d = db.get(Dish, dish_id) or _404()
    form, photo = await dish_form(request)
    data, ctype = await read_photo(photo)
    d.category = category(db, form.category)
    d.name, d.description, d.ingredients = form.name, form.description, form.ingredients
    d.price, d.published = form.price, form.published
    if data is not None:
        d.photo, d.photo_type, d.has_photo = data, ctype, True
    db.commit()
    return go("/admin")


@router.post("/dish/{dish_id}/delete", **UI)
def delete(dish_id: int, form: Annotated[DeleteForm, fastui_form(DeleteForm)], db: Session = Depends(get_db)):
    if form.confirm and (d := db.get(Dish, dish_id)):
        db.delete(d)
        db.commit()
    return go("/admin")


@router.get("/bulk", **UI)
def bulk_page():
    return page(c.Heading(text="Групове завантаження", level=2),
                c.Paragraph(text="Назва страви береться з імені файлу. Страви створюються прихованими: "
                                 "відредагуйте їх і ввімкніть показ."),
                c.ModelForm(model=BulkForm, submit_url="/api/admin/bulk"))


@router.post("/bulk", **UI)
async def bulk(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    name = (form.get("category") or "").strip()
    if not name:
        raise HTTPException(422, "Вкажіть категорію")
    cat = category(db, name)
    show = form.get("published") in ("on", "true", "True", "1")
    for f in form.getlist("files"):
        data, ctype = await read_photo(f)
        if data:
            stem = f.filename.rsplit(".", 1)[0].replace("_", " ").strip() or "Без назви"
            db.add(Dish(category=cat, name=stem, published=show, photo=data, photo_type=ctype, has_photo=True))
    db.commit()
    return go("/admin")


def _404():
    raise HTTPException(404)


app.include_router(router)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.get("/{path:path}")
async def html(path: str):
    html = prebuilt_html(title="SushiBar")
    html = re.sub(r"<html[^>]*>", '<html lang="ru" data-bs-theme="dark">', html, count=1)
    return HTMLResponse(html.replace("</head>", '<link rel="stylesheet" href="/static/theme.css"></head>', 1))
