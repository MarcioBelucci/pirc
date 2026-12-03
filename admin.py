import re
from hmac import compare_digest
from secrets import token_urlsafe
from unicodedata import normalize

import click
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for

from affiliate_offers import validate_affiliate_url
from catalog import validate_product_image
from categories import CATEGORY_GROUPS, grouped_types, product_types
from models import AffiliateOffer, Category, CategoryPlacement, Product, ProductImage, db
from sqlalchemy.exc import IntegrityError
from specifications import SPECIFICATIONS


admin = Blueprint("admin", __name__, url_prefix="/admin")


@admin.before_request
def protect_admin():
    if not current_app.secret_key or not current_app.config["ADMIN_PASSWORD"]:
        abort(404)
    if request.endpoint != "admin.login" and not session.get("admin"):
        return redirect(url_for("admin.login"))
    if "admin_csrf" not in session:
        session["admin_csrf"] = token_urlsafe(32)
    if request.method == "POST":
        supplied = request.form.get("csrf", "").encode()
        if not compare_digest(supplied, session["admin_csrf"].encode()):
            abort(400, description="Formulário inválido. Reabra a página e tente novamente.")


@admin.after_request
def prevent_admin_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@admin.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin"):
        return redirect(url_for("admin.products"))
    if request.method == "POST":
        supplied = request.form.get("password", "").encode()
        if compare_digest(supplied, current_app.config["ADMIN_PASSWORD"].encode()):
            session.clear()
            session["admin"] = True
            return redirect(url_for("admin.products"))
        return render_template("admin/login.html", error="Senha incorreta."), 401
    return render_template("admin/login.html")


@admin.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("admin.login"))


@admin.get("/")
def products():
    items = db.session.scalars(db.select(Product).order_by(Product.category, Product.name)).all()
    return render_template("admin/products.html", products=items, categories={
        slug: label for slug, (_, label) in product_types().items()
    })


@admin.route("/categories/new", methods=["GET", "POST"])
def new_category():
    context = dict(groups=CATEGORY_GROUPS, group=request.form.get("group", ""))
    if request.method == "GET":
        return render_template("admin/category.html", name="", **context)
    name = request.form.get("name", "").strip()
    ascii_name = normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    if len(name) > 100 or not re.fullmatch(r"[a-z][a-z0-9-]{0,49}", slug):
        return render_template("admin/category.html", name=name, error="Informe um nome válido para o tipo.", **context), 400
    if context["group"] not in CATEGORY_GROUPS:
        return render_template("admin/category.html", name=name, error="Selecione uma categoria.", **context), 400
    types = product_types()
    if slug in types or name.casefold() in {label.casefold() for _, label in types.values()}:
        return render_template("admin/category.html", name=name, error="Esse tipo já existe.", **context), 400
    db.session.add(Category(slug=slug, name=name))
    try:
        db.session.flush()
        db.session.add(CategoryPlacement(type_slug=slug, group_slug=context["group"]))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return render_template("admin/category.html", name=name, error="Esse tipo já existe.", **context), 400
    flash("Tipo de produto cadastrado.")
    return redirect(url_for("admin.new_product", category=slug))


def product_values(product):
    model, _ = SPECIFICATIONS.get(product.category, (None, {}))
    specs = db.session.get(model, product.id) if model and product.id is not None else None
    return {
        "name": product.name or "",
        "description": product.description or "",
        "category": product.category or "",
        "price": "" if product.comparison_price is None else f"{product.comparison_price:.2f}",
        "affiliate_url": (product.affiliate_offer.url or "") if product.affiliate_offer else "",
        "image_source": product.image.source if product.image else "",
        "image_alt": product.image.alt if product.image else "",
        **{field: getattr(specs, field, None) or "" for _, fields in SPECIFICATIONS.values() for field in fields},
    }


def validate_edit(values, categories):
    if not values["name"] or len(values["name"]) > 100 or not values["description"] or len(values["description"]) > 10000:
        raise click.ClickException("Informe um nome de até 100 caracteres e uma descrição de até 10.000.")
    if values["category"] not in categories:
        raise click.ClickException("Selecione uma categoria cadastrada.")
    raw_price = values["price"].replace(",", ".")
    if raw_price and not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", raw_price):
        raise click.ClickException("Informe um preço em reais com até duas casas decimais ou deixe o campo vazio.")
    if values["affiliate_url"]:
        validate_affiliate_url(values["affiliate_url"])
    source = values["image_source"]
    if source or values["image_alt"]:
        kind = "url" if "://" in source else "filename"
        validate_product_image({kind: source, "alt": values["image_alt"]}, "Imagem")
    _, fields = SPECIFICATIONS.get(values["category"], (None, {}))
    if any(len(values[field]) > 100 for field in fields):
        raise click.ClickException("Cada especificação deve ter até 100 caracteres.")
    return float(raw_price) if raw_price else None


@admin.route("/products/<int:product_id>", methods=["GET", "POST"])
def edit_product(product_id):
    product = db.session.get(Product, product_id)
    if product is None:
        abort(404)
    return product_form(product)


@admin.route("/products/new", methods=["GET", "POST"])
def new_product():
    return product_form(Product(category=request.args.get("category")))


def product_form(product):
    creating = product.id is None
    types = product_types()
    context = dict(product=product, creating=creating, choice_groups=grouped_types(types),
                   spec_groups={slug: (types[slug][1], fields) for slug, (_, fields) in SPECIFICATIONS.items()})
    values = product_values(product)
    if request.method == "GET":
        return render_template("admin/edit.html", values=values, **context)

    values = {key: request.form.get(key, "").strip() for key in values}
    try:
        price = validate_edit(values, types)
    except click.ClickException as error:
        return render_template(
            "admin/edit.html", values=values, error=error.message, **context
        ), 400

    product.name = values["name"]
    product.description = values["description"]
    product.category = values["category"]
    product.price = price if price is not None else 0
    if creating:
        db.session.add(product)
        db.session.flush()
    db.session.merge(AffiliateOffer(
        product_id=product.id, url=values["affiliate_url"] or None, price_confirmed=price is not None
    ))
    if values["image_source"]:
        db.session.merge(ProductImage(product_id=product.id, source=values["image_source"], alt=values["image_alt"]))
    elif product.image:
        db.session.delete(product.image)
    if product.category in SPECIFICATIONS:
        model, fields = SPECIFICATIONS[product.category]
        db.session.merge(model(
            product_id=product.id, **{field: values[field] or None for field in fields}
        ))
    db.session.commit()
    flash("Produto cadastrado." if creating else "Produto atualizado.")
    return redirect(url_for("admin.edit_product", product_id=product.id))
