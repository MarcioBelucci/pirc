from flask import Flask, render_template, abort, request
from config import Config
from models import db, Listing, Product
from price_history import prices_cli
from scoring import price_score, final_score, PROFILES, PROFILE_LABELS

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
app.cli.add_command(prices_cli)

@app.template_filter("brl")
def format_brl(value):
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
    product_list = Product.query.all()
    return render_template("index.html", products=product_list, profile_labels=PROFILE_LABELS)

@app.route("/product/<int:product_id>")
def product_detail(product_id):
    product = db.session.get(Product, product_id)
    if product is None:
        abort(404)
    listings = db.session.scalars(
        db.select(Listing).filter_by(product_id=product.id).order_by(Listing.id)
    ).all()
    return render_template("product_detail.html", product=product, listings=listings)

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
    if len({product.category for product in products}) > 1:
        return render_template(
            "error.html",
            heading="Selecione produtos da mesma categoria",
            message="Os produtos selecionados pertencem a categorias diferentes. Escolha de dois a três produtos da mesma categoria.",
        ), 400
    lowest_price = min(p.price for p in products)
    highest_price = max(p.price for p in products)
    price_scores = {}
    final_scores = {}
    for product in products:
        try:
            product_price_score = price_score(product.price, lowest_price, highest_price)
        except ValueError:
            product_price_score = None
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

    return render_template(
        "compare.html",
        products=products,
        price_scores=price_scores,
        final_scores=final_scores,
        profile_label=PROFILE_LABELS[profile],
        profile_weights=PROFILES[profile],
        winner_id=winner_id,
    )

if __name__ == "__main__":
    app.run(debug=True)
