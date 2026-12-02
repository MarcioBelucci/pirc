import json
import re
from math import isfinite
from pathlib import Path

import click
from flask.cli import AppGroup
from sqlalchemy.exc import IntegrityError

from affiliate_offers import validate_affiliate_url
from models import AffiliateOffer, CatalogEntry, Listing, NotebookSpecification, Product, db


catalog_cli = AppGroup("catalog")
DEFAULT_CATALOG = Path(__file__).with_name("catalog.json")
SPEC_FIELDS = ("processor", "memory", "storage", "display", "operating_system")
REQUIRED_FIELDS = {"key", "name", "description", "price", "affiliate_url", "specifications"}


def read_catalog(path):
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise click.ClickException(f"Não foi possível ler o catálogo: {error}") from None
    if not isinstance(records, list) or not records:
        raise click.ClickException("O catálogo deve conter uma lista de notebooks.")

    keys = set()
    for index, record in enumerate(records, 1):
        prefix = f"Entrada {index}"
        if (not isinstance(record, dict) or not REQUIRED_FIELDS <= record.keys()
                or record.keys() - REQUIRED_FIELDS - {"listing_id"}):
            raise click.ClickException(f"{prefix}: campos de catálogo inválidos.")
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
        if (not isinstance(specs, dict) or specs.keys() - set(SPEC_FIELDS)
                or any(value is not None and (not isinstance(value, str) or len(value) > 100)
                       for value in specs.values())):
            raise click.ClickException(f"{prefix}: especificações inválidas.")
    return records


def import_notebook(record):
    key = record["key"]
    entry = db.session.get(CatalogEntry, key)
    if entry is None:
        matches = db.session.scalars(
            db.select(Product).filter_by(name=record["name"], category="notebook").limit(2)
        ).all()
        if len(matches) > 1:
            raise click.ClickException(f"Mais de um cadastro corresponde a {record['name']}.")
        product = matches[0] if matches else Product(category="notebook")
        if matches and db.session.scalar(db.select(CatalogEntry).filter_by(product_id=product.id)):
            raise click.ClickException(f"{record['name']} já tem outra chave de catálogo.")
    else:
        product = db.session.get(Product, entry.product_id)
        if product is None:
            raise click.ClickException(f"O produto vinculado à chave {key} não existe.")

    product.name = record["name"]
    product.description = record["description"]
    product.price = record["price"] if record["price"] is not None else 0
    db.session.add(product)
    db.session.flush()
    if entry is None:
        db.session.add(CatalogEntry(key=key, product_id=product.id))

    db.session.merge(AffiliateOffer(
        product_id=product.id, url=record["affiliate_url"], price_confirmed=record["price"] is not None
    ))
    db.session.merge(NotebookSpecification(
        product_id=product.id, **{field: record["specifications"].get(field) for field in SPEC_FIELDS}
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
def import_catalog(path):
    """Import the notebook catalog into the configured database."""
    records = read_catalog(path)
    db.create_all()
    try:
        with db.session.begin():
            for record in records:
                import_notebook(record)
    except IntegrityError:
        raise click.ClickException("Conflito de cadastro. A importação foi revertida.") from None
    click.echo(f"Catálogo importado: {len(records)} notebook(s).")
