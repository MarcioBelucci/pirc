import json
import os
import re
from datetime import datetime, timezone
from decimal import Decimal
from http.client import HTTPSConnection, HTTPException

import click
from flask.cli import AppGroup
from sqlalchemy.exc import IntegrityError

from models import Listing, PriceObservation, Product, db


prices_cli = AppGroup("prices")
MARKETPLACE = "mercado_livre"


def sale_price_cents(external_id, access_token):
    connection = HTTPSConnection("api.mercadolibre.com", timeout=10)
    try:
        connection.request(
            "GET",
            f"/items/{external_id}/sale_price?context=channel_marketplace",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise click.ClickException(f"Mercado Livre devolveu HTTP {response.status}.")
        try:
            payload = json.loads(response.read(), parse_float=Decimal)
        except (ValueError, UnicodeError):
            raise click.ClickException("O Mercado Livre devolveu uma resposta inválida.") from None
    except (OSError, HTTPException):
        raise click.ClickException("Não foi possível consultar o Mercado Livre.") from None
    finally:
        connection.close()

    if not isinstance(payload, dict) or payload.get("currency_id") != "BRL":
        raise click.ClickException("A resposta não contém um preço em reais.")
    amount = payload.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, (int, Decimal)):
        raise click.ClickException("O Mercado Livre devolveu um valor de preço inválido.")
    amount = Decimal(amount)
    if not amount.is_finite() or not 0 <= amount <= Decimal("92233720368547758.07"):
        raise click.ClickException("O Mercado Livre devolveu um valor de preço inválido.")
    cents = amount * 100
    if cents != cents.to_integral_value():
        raise click.ClickException("O Mercado Livre devolveu um preço com fração de centavo.")
    return int(cents)


@prices_cli.command("init")
def init_prices():
    """Create missing tables in the configured database."""
    db.create_all()
    click.echo("Tabelas prontas.")


@prices_cli.command("track")
@click.argument("product_id", type=int)
@click.argument("external_id")
def track_listing(product_id, external_id):
    """Link a Brazilian Mercado Livre listing to a product."""
    external_id = external_id.upper()
    if not re.fullmatch(r"MLB[0-9]{1,37}", external_id):
        raise click.ClickException("Informe o ID do anúncio no formato MLB seguido de números.")
    if db.session.get(Product, product_id) is None:
        raise click.ClickException("Produto não encontrado.")
    db.session.add(Listing(product_id=product_id, marketplace=MARKETPLACE, external_id=external_id))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise click.ClickException("Este anúncio já está vinculado a um produto.") from None
    click.echo(f"Acompanhando {external_id}.")


@prices_cli.command("collect")
@click.argument("external_id")
def collect_listing(external_id):
    """Record the current price of a tracked listing."""
    token = os.environ.get("MERCADO_LIVRE_ACCESS_TOKEN")
    if not token:
        raise click.ClickException("Configure MERCADO_LIVRE_ACCESS_TOKEN no ambiente.")
    listing = db.session.scalar(
        db.select(Listing).filter_by(marketplace=MARKETPLACE, external_id=external_id.upper())
    )
    if listing is None:
        raise click.ClickException("Anúncio não acompanhado. Vincule-o com prices track.")

    amount_cents = sale_price_cents(listing.external_id, token)
    db.session.add(PriceObservation(
        listing_id=listing.id, amount_cents=amount_cents, currency="BRL",
        observed_at=datetime.now(timezone.utc).replace(tzinfo=None),
    ))
    db.session.commit()
    click.echo(f"Preço registrado para {listing.external_id}.")
