import json
from base64 import b64decode
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine

from app import app, db
from catalog import DEFAULT_CATALOG
from models import CatalogEntry, Listing, PriceObservation, Product


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(app.app_context())
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.enterContext(patch.dict(db.engines, {None: engine}))
        self.addCleanup(db.session.remove)
        self.runner = app.test_cli_runner()

    def run_import(self, path=None):
        db.session.remove()
        return self.runner.invoke(args=["catalog", "import", *([str(path)] if path else [])])

    def test_launch_import_only_includes_notebooks(self):
        for _ in range(2):
            result = self.runner.invoke(args=["catalog", "import", "--category", "notebook"])
            self.assertEqual(result.exit_code, 0, result.output)
        products = db.session.scalars(db.select(Product)).all()
        self.assertEqual(len(products), 2)
        self.assertTrue(all(product.category == "notebook" for product in products))
        self.assertTrue(all(product.comparison_price is None for product in products))
        client = app.test_client()
        self.assertNotIn("Kit Sonic", client.get("/").get_data(as_text=True))
        response = client.get("/compare/acer-vs-asus")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(as_text=True).count('rel="sponsored"'), 2)

    def test_fresh_database_import_repeats_and_updates_by_key(self):
        for _ in range(2):
            result = self.run_import()
            self.assertEqual(result.exit_code, 0, result.output)
        products = db.session.scalars(db.select(Product).order_by(Product.id)).all()
        self.assertEqual(len(products), 3)
        sonic = products[2]
        self.assertEqual(sonic.category, "toy")
        self.assertIn(
            'src="https://http2.mlstatic.com/D_NQ_NP_2X_676174-MLA121230688187_112026-F.webp"',
            app.test_client().get(f"/product/{sonic.id}").get_data(as_text=True),
        )
        original_id = products[0].id
        body = app.test_client().get(f"/compare?ids={original_id},{products[1].id}").get_data(as_text=True)
        for text in ("Intel Core i5-13420H", "Intel Core i3-N305", "https://meli.la/2ijDmGu", "https://meli.la/1qbHAqg"):
            self.assertIn(text, body)
        self.assertEqual(body.count("Preço: Indisponível"), 2)
        client = app.test_client()
        featured = client.get("/compare/acer-vs-asus")
        self.assertEqual(featured.status_code, 200)
        featured_body = featured.get_data(as_text=True)
        self.assertIn('href="/">Voltar à seleção de produtos', featured_body)
        self.assertIn("Intel Core i3-N305", featured_body)
        self.assertIn("Qual notebook combina com seu uso?", featured_body)
        self.assertIn("Acer Aspire Go 15 AG15-71P-54PD (8 GB) oferece mais folga", featured_body)
        self.assertIn("ASUS Vivobook Go E1504GA-NJ447 (4 GB)", featured_body)
        self.assertIn("Com 4 GB, priorize tarefas leves", featured_body)
        self.assertIn("Todos têm SSD de 256 GB", featured_body)
        self.assertEqual(featured_body.count("Preço: Indisponível"), 2)
        home = client.get("/").get_data(as_text=True)
        self.assertIn('href="/compare/acer-vs-asus"', home)
        self.assertIn("<h3>Eletrônicos</h3>", home)
        self.assertIn("<h4>Notebooks</h4>", home)
        self.assertIn("<h3>Brinquedos</h3>", home)
        self.assertIn("<h4>Figuras e bonecos</h4>", home)
        self.assertEqual(db.session.scalar(db.select(db.func.count(Listing.id))), 2)

        records = json.loads(DEFAULT_CATALOG.read_text(encoding="utf-8"))
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "changed.json"
        records[0]["name"] = "Updated Acer"
        path.write_text(json.dumps(records), encoding="utf-8")
        result = self.run_import(path)
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(db.session.get(Product, original_id).name, "Updated Acer")

        records[0]["name"] = "This change must roll back"
        records[1]["listing_id"] = records[0]["listing_id"]
        path.write_text(json.dumps(records), encoding="utf-8")
        result = self.run_import(path)
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("já pertence a outro produto", result.output)
        self.assertEqual(db.session.get(Product, original_id).name, "Updated Acer")

    def test_first_import_reuses_existing_product_and_listing(self):
        db.create_all()
        product = Product(id=50, name="Acer Aspire Go 15 AG15-71P-54PD",
                          category="notebook", description="Before import", price=0)
        db.session.add(product)
        db.session.add(Listing(id=20, product_id=50, marketplace="mercado_livre", external_id="MLB8010118088"))
        db.session.flush()
        db.session.add(PriceObservation(
            listing_id=20, amount_cents=199900, currency="BRL", observed_at=datetime(2026, 1, 1)
        ))
        db.session.commit()

        result = self.run_import()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(db.session.get(CatalogEntry, "acer-aspire-go-15-ag15-71p-54pd").product_id, 50)
        self.assertEqual(db.session.get(Listing, 20).product_id, 50)
        self.assertEqual(db.session.get(Listing, 20).observations[0].amount_cents, 199900)
        self.assertEqual(db.session.scalar(db.select(db.func.count(Product.id))), 3)

    def test_product_image_import_and_rendering(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.addCleanup(setattr, app, "static_folder", app.static_folder)
        app.static_folder = str(directory)
        images = directory / "images" / "products"
        images.mkdir(parents=True)
        image = images / "notebook.png"
        records = json.loads(DEFAULT_CATALOG.read_text(encoding="utf-8"))
        records[0]["image"] = {"filename": image.name, "alt": "Notebook visto de frente"}
        path = directory / "catalog.json"
        path.write_text(json.dumps(records), encoding="utf-8")

        missing = self.run_import(path)
        self.assertNotEqual(missing.exit_code, 0)
        self.assertIn("imagem não encontrada", missing.output)
        image.write_bytes(b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jP1sAAAAASUVORK5CYII="
        ))
        result = self.run_import(path)
        self.assertEqual(result.exit_code, 0, result.output)
        client = app.test_client()
        for route in ("/", "/compare/acer-vs-asus", "/product/1"):
            with self.subTest(route=route):
                response = client.get(route)
                self.assertEqual(response.status_code, 200)
                body = response.get_data(as_text=True)
                self.assertIn('src="/static/images/products/notebook.png"', body)
                self.assertIn('alt="Notebook visto de frente"', body)
        with client.get("/static/images/products/notebook.png") as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data, image.read_bytes())

        records[0]["image"] = None
        path.write_text(json.dumps(records), encoding="utf-8")
        result = self.run_import(path)
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Imagem ainda não cadastrada", client.get("/product/1").get_data(as_text=True))
