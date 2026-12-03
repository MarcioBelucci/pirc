import re

from flask import Flask, render_template, abort, request
from config import Config
from models import db, CatalogEntry, Listing, Product
from price_history import prices_cli
from affiliate_offers import offers_cli
from admin import admin
from categories import grouped_types, product_types
from catalog import catalog_cli
from scoring import price_score, final_score, PROFILES, PROFILE_LABELS
from specifications import SPECIFICATIONS

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
app.cli.add_command(prices_cli)
app.cli.add_command(offers_cli)
app.register_blueprint(admin)
app.cli.add_command(catalog_cli)

FEATURED_NOTEBOOK_KEYS = ("acer-aspire-go-15-ag15-71p-54pd", "asus-vivobook-go-e1504ga-nj447")


def featured_notebooks():
    statement = (
        db.select(CatalogEntry.key, Product)
        .join(Product, Product.id == CatalogEntry.product_id)
        .where(CatalogEntry.key.in_(FEATURED_NOTEBOOK_KEYS), Product.category == "notebook")
    )
    products = dict(db.session.execute(statement).all())
    return [products[key] for key in FEATURED_NOTEBOOK_KEYS if key in products]

@app.template_filter("brl")
def format_brl(value):
    if value is None:
        return "Indisponível"
    return "R$ " + f"{value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


@app.template_filter("brl_cents")
def format_brl_cents(value):
    reais, cents = divmod(value, 100)
    return f"R$ {reais:,}".replace(",", ".") + f",{cents:02d}"


@app.errorhandler(400)
def bad_request(error):
    return render_template("error.html", heading="Solicitação inválida", message=error.description), 400


@app.errorhandler(404)
def not_found(error):
    return render_template(
        "error.html",
        heading="Página não encontrada",
        message="O produto ou a página que você procurou pode ter sido removido ou movido.",
    ), 404


@app.route("/")
def home():
    groups = {}
    for product in db.session.scalars(db.select(Product).order_by(Product.category, Product.name, Product.id)):
        groups.setdefault(product.category, []).append(product)
    visible_types = {slug: info for slug, info in product_types().items() if slug in groups}
    return render_template(
        "index.html",
        product_groups=groups,
        catalog_groups=grouped_types(visible_types),
        type_labels={slug: name for slug, (_, name) in visible_types.items()},
        profile_labels=PROFILE_LABELS,
        has_featured_comparison=len(featured_notebooks()) == len(FEATURED_NOTEBOOK_KEYS),
    )


@app.route("/compare/acer-vs-asus")
def featured_comparison():
    products = featured_notebooks()
    if len(products) != len(FEATURED_NOTEBOOK_KEYS):
        abort(404)
    return render_comparison(products, "balanced")

@app.route("/product/<int:product_id>")
def product_detail(product_id):
    product = db.session.get(Product, product_id)
    if product is None:
        abort(404)
    listings = db.session.scalars(
        db.select(Listing).filter_by(product_id=product.id).order_by(Listing.id)
    ).all()
    model, fields = SPECIFICATIONS.get(product.category, (None, {}))
    specification = db.session.get(model, product.id) if model else None
    return render_template(
        "product_detail.html", product=product, listings=listings,
        type_label=product_types()[product.category][1],
        specification_rows={label: getattr(specification, field, None) for field, label in fields.items()},
    )

@app.route("/compare")
def compare():
    ids = request.args.getlist("ids")
    profile = request.args.get("profile", "balanced")
    if profile not in PROFILES:
        abort(400, description="Escolha um perfil de comparação disponível na listagem.")
    try:
        product_ids = set([int(parte) for item in ids for parte in item.split(",")])
    except ValueError:
        abort(400, description="A seleção contém um identificador de produto inválido. Selecione os produtos pela listagem.")
    if not 2 <= len(product_ids) <= 3:
        abort(400, description="Selecione de dois a três produtos diferentes para comparar.")
    products = Product.query.filter(Product.id.in_(product_ids)).all()
    if len(products) != len(product_ids):
        abort(404)
    return render_comparison(products, profile)


def notebook_guidance(products, specifications):
    memory_options = []
    for product in products:
        spec = specifications.get(product.id)
        memory = re.fullmatch(r"\s*([1-9][0-9]{0,4})\s*GB\s*", spec.memory or "", re.IGNORECASE) if spec else None
        if memory:
            memory_options.append((int(memory[1]), product.name))

    guidance = []
    if len(memory_options) >= 2:
        lower_memory = min(amount for amount, _ in memory_options)
        higher_memory = max(amount for amount, _ in memory_options)
        if lower_memory < higher_memory:
            lower_models = " e ".join(name for amount, name in memory_options if amount == lower_memory)
            higher_models = " e ".join(name for amount, name in memory_options if amount == higher_memory)
            guidance.append(
                f"{higher_models} ({higher_memory} GB) oferece mais folga de memória que "
                f"{lower_models} ({lower_memory} GB) para manter abas, documentos e chamadas abertos ao mesmo tempo."
            )
            if lower_memory <= 4:
                guidance.append(
                    f"Com {lower_memory} GB, priorize tarefas leves, como leitura, e-mail e edição de documentos "
                    "com poucas abas abertas."
                )

    storage = [getattr(specifications.get(product.id), "storage", None) for product in products]
    if all(storage) and len(set(storage)) == 1:
        guidance.append(f"Todos têm {storage[0]}. A capacidade de armazenamento é igual nesta comparação.")
    return guidance


def render_comparison(products, profile):
    if len({product.category for product in products}) > 1:
        return render_template(
            "error.html",
            heading="Selecione produtos do mesmo tipo",
            message="Os produtos selecionados pertencem a tipos diferentes. Escolha de dois a três produtos do mesmo tipo.",
        ), 400
    confirmed_prices = [p.comparison_price for p in products if p.comparison_price is not None]
    price_bounds = (min(confirmed_prices), max(confirmed_prices)) if len(confirmed_prices) >= 2 else None
    price_scores = {}
    final_scores = {}
    for product in products:
        product_price_score = None
        if price_bounds is not None and product.comparison_price is not None:
            try:
                product_price_score = price_score(product.comparison_price, *price_bounds)
            except ValueError:
                pass
        price_scores[product.id] = product_price_score
        final_scores[product.id] = (
            final_score(product_price_score, product.score, profile)
            if product_price_score is not None
            else None
        )
    winner_id = None
    if None not in final_scores.values():
        highest_score = max(final_scores.values())
        leaders = [product_id for product_id, score in final_scores.items() if score == highest_score]
        if len(leaders) == 1:
            winner_id = leaders[0]

    specification_rows = {}
    buying_guidance = []
    product_type = products[0].category
    if product_type in SPECIFICATIONS:
        model, fields = SPECIFICATIONS[product_type]
        specifications = {
            spec.product_id: spec
            for spec in db.session.scalars(
                db.select(model).where(
                    model.product_id.in_([product.id for product in products])
                )
            )
        }
        specification_rows = {
            label: [getattr(specifications.get(product.id), field, None) for product in products]
            for field, label in fields.items()
        }
        if product_type == "notebook":
            buying_guidance = notebook_guidance(products, specifications)

    return render_template(
        "compare.html",
        products=products,
        type_label=product_types()[product_type][1],
        specification_rows=specification_rows,
        buying_guidance=buying_guidance,
        price_scores=price_scores,
        final_scores=final_scores,
        profile_label=PROFILE_LABELS[profile],
        profile_weights=PROFILES[profile],
        has_affiliate_links=any(p.affiliate_offer and p.affiliate_offer.url for p in products),
        has_unconfirmed_prices=len(confirmed_prices) < len(products),
        winner_id=winner_id,
    )

if __name__ == "__main__":
    app.run(debug=True)
