import json
import re
from math import isfinite
from pathlib import Path
from urllib.parse import urlsplit

import click
from flask import current_app
from flask.cli import AppGroup
from sqlalchemy.exc import IntegrityError

from affiliate_offers import validate_affiliate_url
from models import AffiliateOffer, CatalogEntry, Listing, Product, ProductImage, db
from specifications import SPECIFICATIONS


catalog_cli = AppGroup("catalog")
DEFAULT_CATALOG = Path(__file__).with_name("catalog.json")
REQUIRED_FIELDS = {"key", "name", "description", "price", "affiliate_url", "specifications"}


def read_catalog(path):
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise click.ClickException(f"Não foi possível ler o catálogo: {error}") from None
    if not isinstance(records, list) or not records:
        raise click.ClickException("O catálogo deve conter uma lista de produtos.")

    keys = set()
    for index, record in enumerate(records, 1):
        prefix = f"Entrada {index}"
        if (not isinstance(record, dict) or not REQUIRED_FIELDS <= record.keys()
                or record.keys() - REQUIRED_FIELDS - {"listing_id", "image", "category"}):
            raise click.ClickException(f"{prefix}: campos de catálogo inválidos.")
        category = record.get("category", "notebook")
        if not isinstance(category, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,49}", category):
            raise click.ClickException(f"{prefix}: categoria inválida.")
        key = record["key"]
        if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,99}", key) or key in keys:
            raise click.ClickException(f"{prefix}: chave inválida ou duplicada.")
        keys.add(key)
        name, description = record["name"], record["description"]
        if not isinstance(name, str) or not name.strip() or len(name) > 100:
            raise click.ClickException(f"{prefix}: nome inválido.")
        if not isinstance(description, str) or not description.strip():
            raise click.ClickException(f"{prefix}: descrição inválida.")
        price = record["price"]
        if price is not None and (
            type(price) not in (int, float) or not 0 <= price <= 1e308 or not isfinite(price)
        ):
            raise click.ClickException(f"{prefix}: preço inválido.")
        url = record["affiliate_url"]
        if url is not None:
            if not isinstance(url, str):
                raise click.ClickException(f"{prefix}: link de afiliado inválido.")
            validate_affiliate_url(url)
        listing_id = record.get("listing_id")
        if listing_id is not None and (
            not isinstance(listing_id, str) or not re.fullmatch(r"MLB[0-9]{1,37}", listing_id)
        ):
            raise click.ClickException(f"{prefix}: ID do anúncio inválido.")
        specs = record["specifications"]
        _, fields = SPECIFICATIONS.get(category, (None, {}))
        if (not isinstance(specs, dict) or specs.keys() - fields.keys()
                or any(value is not None and (not isinstance(value, str) or len(value) > 100)
                       for value in specs.values())):
            raise click.ClickException(f"{prefix}: especificações inválidas.")
        image = record.get("image")
        if image is not None:
            validate_product_image(image, prefix)
    return records


def validate_product_image(image, prefix):
    if not isinstance(image, dict) or image.keys() not in ({"filename", "alt"}, {"url", "alt"}):
        raise click.ClickException(f"{prefix}: informe filename ou url, junto com alt.")
    alt = image["alt"]
    if not isinstance(alt, str) or not alt.strip() or len(alt) > 200:
        raise click.ClickException(f"{prefix}: texto alternativo inválido.")
    if "url" in image:
        url = image["url"]
        if (not isinstance(url, str) or not url.startswith("https://") or len(url) > 2048
                or any(ord(char) < 33 or char.isspace() for char in url)):
            raise click.ClickException(f"{prefix}: URL de imagem inválida.")
        try:
            parsed = urlsplit(url)
        except ValueError:
            raise click.ClickException(f"{prefix}: URL de imagem inválida.") from None
        if (parsed.scheme != "https" or parsed.netloc.lower() != "http2.mlstatic.com"
                or not re.fullmatch(r"/[a-zA-Z0-9_.-]+\.(webp|avif|png|jpg|jpeg)", parsed.path)
                or parsed.fragment):
            raise click.ClickException(f"{prefix}: informe uma URL HTTPS direta de imagem do Mercado Livre.")
        return
    filename = image["filename"]
    if not isinstance(filename, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,149}\.(webp|avif|png|jpg|jpeg)", filename):
        raise click.ClickException(f"{prefix}: nome de arquivo de imagem inválido.")
    if not (Path(current_app.static_folder) / "images" / "products" / filename).is_file():
        raise click.ClickException(f"{prefix}: imagem não encontrada em static/images/products: {filename}")


def import_product(record):
    key = record["key"]
    category = record.get("category", "notebook")
    entry = db.session.get(CatalogEntry, key)
    if entry is None:
        matches = db.session.scalars(
            db.select(Product).filter_by(name=record["name"], category=category).limit(2)
        ).all()
        if len(matches) > 1:
            raise click.ClickException(f"Mais de um cadastro corresponde a {record['name']}.")
        product = matches[0] if matches else Product()
        if matches and db.session.scalar(db.select(CatalogEntry).filter_by(product_id=product.id)):
            raise click.ClickException(f"{record['name']} já tem outra chave de catálogo.")
    else:
        product = db.session.get(Product, entry.product_id)
        if product is None:
            raise click.ClickException(f"O produto vinculado à chave {key} não existe.")

    product.name = record["name"]
    product.category = category
    product.description = record["description"]
    product.price = record["price"] if record["price"] is not None else 0
    db.session.add(product)
    db.session.flush()
    if entry is None:
        db.session.add(CatalogEntry(key=key, product_id=product.id))

    db.session.merge(AffiliateOffer(
        product_id=product.id, url=record["affiliate_url"], price_confirmed=record["price"] is not None
    ))
    if category in SPECIFICATIONS:
        model, fields = SPECIFICATIONS[category]
        db.session.merge(model(
            product_id=product.id, **{field: record["specifications"].get(field) for field in fields}
        ))
    if "image" in record:
        if record["image"] is None:
            image = db.session.get(ProductImage, product.id)
            if image is not None:
                db.session.delete(image)
        else:
            image = record["image"]
            db.session.merge(ProductImage(
                product_id=product.id, source=image.get("url") or image["filename"], alt=image["alt"]
            ))
    external_id = record.get("listing_id")
    if external_id:
        listing = db.session.scalar(
            db.select(Listing).filter_by(marketplace="mercado_livre", external_id=external_id)
        )
        if listing is None:
            db.session.add(Listing(product_id=product.id, marketplace="mercado_livre", external_id=external_id))
        elif listing.product_id != product.id:
            raise click.ClickException(f"O anúncio {external_id} já pertence a outro produto.")


@catalog_cli.command("import")
@click.argument("path", type=click.Path(dir_okay=False, path_type=Path), default=DEFAULT_CATALOG)
@click.option("--category", help="Import only products in this category.")
def import_catalog(path, category):
    """Import the product catalog into the configured database."""
    records = read_catalog(path)
    if category is not None:
        records = [record for record in records if record.get("category", "notebook") == category]
        if not records:
            raise click.ClickException(f"Nenhum produto encontrado na categoria {category}.")
    db.create_all()
    try:
        with db.session.begin():
            for record in records:
                import_product(record)
    except IntegrityError:
        raise click.ClickException("Conflito de cadastro. A importação foi revertida.") from None
    click.echo(f"Catálogo importado: {len(records)} produto(s).")
