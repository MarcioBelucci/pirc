import unittest
from unittest.mock import patch

from sqlalchemy import create_engine

from app import app, db
from models import Listing, Product


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(app.app_context())
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.enterContext(patch.dict(db.engines, {None: engine}))
        self.addCleanup(db.session.remove)
        self.enterContext(patch.dict(app.config, SECRET_KEY="test-secret", ADMIN_PASSWORD="test-password"))
        result = app.test_cli_runner().invoke(args=["catalog", "import", "--category", "notebook"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.client = app.test_client()

    def csrf(self):
        with self.client.session_transaction() as session:
            return session["admin_csrf"]

    def test_login_edit_and_logout(self):
        self.assertEqual(self.client.get("/admin/products/1").status_code, 302)
        self.assertEqual(self.client.get("/admin/login").status_code, 200)
        token = self.csrf()
        self.assertEqual(self.client.post("/admin/login", data={"password": "test-password"}).status_code, 400)
        self.assertEqual(self.client.post("/admin/login", data={"csrf": token, "password": "wrong"}).status_code, 401)
        response = self.client.post("/admin/login", data={"csrf": token, "password": "test-password"}, follow_redirects=True)
        self.assertIn(b"Acer Aspire Go 15", response.data)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

        values = {
            "csrf": self.csrf(),
            "name": "Acer editado",
            "description": "Descrição atualizada.",
            "category": "notebook",
            "price": "2.50",
            "memory": "16 GB",
            "affiliate_url": "https://meli.la/offer-test",
            "image_source": "https://http2.mlstatic.com/test.webp",
            "image_alt": "Notebook aberto",
        }
        self.assertEqual(self.client.post("/admin/products/1", data={**values, "csrf": "wrong"}).status_code, 400)
        invalid = self.client.post("/admin/products/1", data={**values, "affiliate_url": "https://example.com/offer"})
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("Aspire Go", db.session.get(Product, 1).name)

        response = self.client.post("/admin/products/1", data=values, follow_redirects=True)
        self.assertIn(b"Produto atualizado.", response.data)
        visible = self.client.get("/compare/acer-vs-asus").get_data(as_text=True)
        for expected in ("Acer editado", "16 GB", "R$ 2,50", "https://meli.la/offer-test", "Notebook aberto"):
            self.assertIn(expected, visible)
        self.assertEqual(db.session.scalar(db.select(Listing.product_id).filter_by(external_id="MLB8010118088")), 1)

        response = self.client.post("/admin/products/1", data={**values, "price": "", "image_source": "", "image_alt": ""})
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(db.session.get(Product, 1).comparison_price)
        self.assertIsNone(db.session.get(Product, 1).image)
        self.assertEqual(self.client.post("/admin/logout", data={"csrf": self.csrf()}).status_code, 302)
        self.assertEqual(self.client.get("/admin/products/1").status_code, 302)

    def test_admin_disabled_without_password(self):
        with patch.dict(app.config, ADMIN_PASSWORD=None):
            self.assertEqual(self.client.get("/admin/login").status_code, 404)

    def test_create_category_and_product(self):
        self.client.get("/admin/login")
        self.client.post("/admin/login", data={"csrf": self.csrf(), "password": "test-password"})
        self.client.get("/admin/")
        token = self.csrf()
        category = {"csrf": token, "name": "Áudio portátil", "group": "electronics"}
        self.assertEqual(self.client.post("/admin/categories/new", data=category).status_code, 302)
        self.assertEqual(self.client.post("/admin/categories/new", data=category).status_code, 400)
        form = self.client.get("/admin/products/new?category=audio-portatil").get_data(as_text=True)
        self.assertIn('value="audio-portatil" selected>Áudio portátil', form)

        product = {
            "csrf": token, "name": "Caixa portátil", "description": "Caixa de som Bluetooth.",
            "category": "invalid", "affiliate_url": "https://meli.la/offer-test",
            "image_source": "https://http2.mlstatic.com/test.webp", "image_alt": "Caixa de som",
        }
        self.assertEqual(self.client.post("/admin/products/new", data=product).status_code, 400)
        created = self.client.post(
            "/admin/products/new", data={**product, "category": "audio-portatil"}, follow_redirects=True
        )
        self.assertIn(b"Produto cadastrado.", created.data)
        home = self.client.get("/").get_data(as_text=True)
        self.assertIn("<h3>Eletrônicos</h3>", home)
        self.assertIn("<h4>Áudio portátil</h4>", home)
        self.assertIn("Caixa portátil", home)
        self.assertIn("https://http2.mlstatic.com/test.webp", home)
        saved = db.session.scalar(db.select(Product).filter_by(name="Caixa portátil"))
        self.assertIsNone(saved.comparison_price)
        self.assertEqual(saved.affiliate_offer.url, "https://meli.la/offer-test")

    def test_toy_specifications_appear_in_comparison(self):
        self.client.get("/admin/login")
        self.client.post("/admin/login", data={"csrf": self.csrf(), "password": "test-password"})
        self.client.get("/admin/products/new")
        for name, pieces in (("Kit A", "5 bonecos"), ("Kit B", "8 bonecos")):
            response = self.client.post("/admin/products/new", data={
                "csrf": self.csrf(), "name": name, "description": "Kit de figuras.",
                "category": "toy", "pieces": pieces, "size": "10 cm",
            })
            self.assertEqual(response.status_code, 302)
        compare = self.client.get("/compare?ids=3,4")
        self.assertEqual(compare.status_code, 200)
        body = compare.get_data(as_text=True)
        self.assertIn("Quantidade de peças", body)
        self.assertIn("5 bonecos", body)
        self.assertIn("8 bonecos", body)
        self.assertIn("Não informado", body)
        self.assertNotIn("Memória RAM", body)

    def test_lighting_and_fishing_specifications(self):
        self.client.get("/admin/login")
        self.client.post("/admin/login", data={"csrf": self.csrf(), "password": "test-password"})
        self.client.get("/admin/products/new")
        for product_type, field, label, value in (
            ("light-bulb", "luminous_flux", "Fluxo luminoso", "800 lm"),
            ("fishing-rod", "rod_length", "Comprimento", "1,80 m"),
            ("fishing-reel", "line_capacity", "Capacidade de linha", "150 m de 0,25 mm"),
        ):
            with self.subTest(product_type=product_type):
                ids = []
                for suffix in ("A", "B"):
                    response = self.client.post("/admin/products/new", data={
                        "csrf": self.csrf(), "name": f"Produto {product_type} {suffix}",
                        "description": "Produto de teste.", "category": product_type, field: value,
                    })
                    self.assertEqual(response.status_code, 302)
                    ids.append(response.location.rsplit("/", 1)[-1])
                detail = self.client.get(f"/product/{ids[0]}").get_data(as_text=True)
                comparison = self.client.get("/compare?ids=" + ",".join(ids))
                self.assertEqual(comparison.status_code, 200)
                for body in (detail, comparison.get_data(as_text=True)):
                    self.assertIn(label, body)
                    self.assertIn(value, body)
                    self.assertIn("Não informado", body)
                    self.assertNotIn("Memória RAM", body)
