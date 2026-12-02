import os
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine

from app import app, db
from models import PriceObservation, Product


class PriceHistoryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(app.app_context())
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.enterContext(patch.dict(db.engines, {None: engine}))
        self.addCleanup(db.session.remove)
        self.runner = app.test_cli_runner()
        self.client = app.test_client()
        self.assertEqual(self.runner.invoke(args=["prices", "init"]).exit_code, 0)
        db.session.add(Product(name="Phone", description="Test", price=1000, category="phone"))
        db.session.commit()

    def run_prices(self, *args):
        return self.runner.invoke(args=["prices", *args])

    def test_history_separates_listings_and_preserves_observations_after_failures(self):
        self.assertIn("ainda não tem anúncios", self.client.get("/product/1").get_data(as_text=True))
        for item in ("MLB100", "MLB200"):
            self.assertEqual(self.run_prices("track", "1", item).exit_code, 0)
        self.assertEqual(self.run_prices("track", "1", "mlb100").exit_code, 1)

        with patch.dict(os.environ, {"MERCADO_LIVRE_ACCESS_TOKEN": "test-token"}):
            with patch("price_history.HTTPSConnection") as connection:
                response = connection.return_value.getresponse.return_value
                response.status = 200
                for amount in (b"999.90", b"1100.50"):
                    response.read.return_value = b'{"currency_id":"BRL","amount":' + amount + b'}'
                    self.assertEqual(self.run_prices("collect", "MLB100").exit_code, 0)
                connection.return_value.request.assert_called_with(
                    "GET", "/items/MLB100/sale_price?context=channel_marketplace",
                    headers={"Authorization": "Bearer test-token"},
                )
                before = self.client.get("/product/1").get_data(as_text=True)
                for payload in (b'{"currency_id":"BRL","amount":1.001}', b'{"currency_id":"USD","amount":1}'):
                    response.read.return_value = payload
                    self.assertEqual(self.run_prices("collect", "MLB100").exit_code, 1)
                response.status = 403
                self.assertEqual(self.run_prices("collect", "MLB100").exit_code, 1)

        self.assertEqual(db.session.scalar(db.select(db.func.count(PriceObservation.id))), 2)
        self.assertEqual(self.client.get("/product/1").get_data(as_text=True), before)
        self.assertIn("Último preço confirmado: R$ 1.100,50", before)
        self.assertRegex(before, r"Menor preço observado desde [\d/]+: R\$ 999,90")
        self.assertIn("Última coleta:", before)
        self.assertIn("MLB200", before)
        self.assertIn("Este anúncio ainda não tem preços registrados.", before)
