import unittest
from unittest.mock import patch

from sqlalchemy import create_engine

from app import app, db
from models import NotebookSpecification, Product


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(app.app_context())
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.enterContext(patch.dict(db.engines, {None: engine}))
        self.addCleanup(db.session.remove)
        db.create_all()

        db.session.add_all([
            Product(name=name, description="Test product", category=category, price=price, score=score)
            for name, category, price, score in [
                ("Phone A", "phone", 1000, 3),
                ("Phone B", "phone", 3000, 5),
                ("Phone C", "phone", 2000, None),
                ("Phone D", "phone", 1000, 3),
                ("Keyboard", "keyboard", 200, 4),
                ("Zero A", "phone", 0, 3),
                ("Zero B", "phone", 0, None),
            ]
        ])
        db.session.commit()
        self.client = app.test_client()

    def test_profiles_show_expected_scores_and_winner(self):
        cases = [
            ("", "Equilibrado", (50, 50), (6.8, 6.2), "Phone A"),
            ("&profile=best_value", "Custo-benefício", (70, 30), (7.0, 4.8), "Phone A"),
            ("&profile=best_quality", "Qualidade", (30, 70), (6.4, 7.8), "Phone B"),
        ]
        for query, label, (price_weight, rating_weight), scores, winner in cases:
            with self.subTest(profile=label):
                response = self.client.get("/compare?ids=1&ids=2" + query)
                self.assertEqual(response.status_code, 200)
                body = response.get_data(as_text=True)
                self.assertIn(f"Perfil aplicado: {label}", body)
                self.assertIn(f"{price_weight}% da nota de preço e {rating_weight}% da avaliação", body)
                self.assertIn("R$ 1.000,00", body)
                for score in scores:
                    self.assertIn(f"Nota final: {score}</p>", body)
                self.assertRegex(body, rf"<h3>{winner}</h3>\s*<p><strong>Maior nota final")
                self.assertEqual(body.count("Maior nota final"), 1)

    def test_tied_or_missing_scores_do_not_highlight_a_winner(self):
        for ids in ("1,4", "1,2,3"):
            with self.subTest(ids=ids):
                response = self.client.get("/compare", query_string={"ids": ids})
                self.assertEqual(response.status_code, 200)
                body = response.get_data(as_text=True)
                self.assertNotIn("Maior nota final", body)
                if ids == "1,2,3":
                    self.assertIn("Nota final: sem avaliações ainda", body)

    def test_zero_prices_show_unavailable_scores(self):
        response = self.client.get("/compare?ids=6,7")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertEqual(body.count("Nota de preço: Indisponível"), 2)
        self.assertEqual(body.count("Nota final: Indisponível"), 2)
        self.assertIn("Nota: 3.0", body)

    def test_affiliate_links_and_unconfirmed_prices(self):
        db.session.add_all([
            Product(name="Acer Aspire Go 15", description="8 GB de RAM", category="notebook", price=0, score=4),
            Product(name="Notebook Test", description="16 GB de RAM", category="notebook", price=2500, score=5),
        ])
        db.session.commit()
        runner = app.test_cli_runner()
        db.session.add_all([
            NotebookSpecification(product_id=8, processor="Intel Core i5", memory="8 GB"),
            NotebookSpecification(product_id=9, processor="Intel Core i3"),
        ])
        db.session.commit()
        for product_id, url, price_status in [
            ("8", "https://meli.la/test-acer", "--price-pending"),
            ("9", "https://meli.la/test-notebook", "--price-confirmed"),
        ]:
            result = runner.invoke(args=["offers", "set", product_id, "--url", url, price_status])
            self.assertEqual(result.exit_code, 0, result.output)
        invalid = runner.invoke(args=["offers", "set", "8", "--url", "https://meli.la@example.com/test"])
        self.assertEqual(invalid.exit_code, 1)

        response = self.client.get("/compare?ids=8,9")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("8 GB de RAM", body)
        self.assertIn("16 GB de RAM", body)
        self.assertRegex(body, r'<th scope="row">Processador</th>\s*<td>Intel Core i5</td>\s*<td>Intel Core i3</td>')
        self.assertRegex(body, r'<th scope="row">Memória RAM</th>\s*<td>8 GB</td>\s*<td>Não informado</td>')
        self.assertNotIn("Qual notebook combina com seu uso?", body)
        self.assertIn("pode receber uma comissão", body)
        self.assertIn('href="https://meli.la/test-acer" rel="sponsored"', body)
        self.assertIn('href="https://meli.la/test-notebook" rel="sponsored"', body)
        self.assertEqual(body.count("Ver oferta no Mercado Livre"), 2)
        self.assertIn("Preço: Indisponível", body)
        self.assertIn("Preço: R$ 2.500,00", body)
        self.assertEqual(body.count("Nota de preço: Indisponível"), 2)
        self.assertNotIn("Maior nota final", body)
        self.assertNotIn("R$ 0,00", body)
        self.assertIn("Preço: Indisponível", self.client.get("/product/8").get_data(as_text=True))

    def test_pending_price_does_not_change_other_products_scores(self):
        result = app.test_cli_runner().invoke(args=["offers", "set", "3", "--price-pending"])
        self.assertEqual(result.exit_code, 0, result.output)
        response = self.client.get("/compare?ids=1,2,3")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Nota final: 6.8", body)
        self.assertIn("Nota final: 6.2", body)
        self.assertEqual(body.count("Nota final: Indisponível"), 1)
        self.assertNotIn("Maior nota final", body)

    def test_mixed_categories_show_a_link_back(self):
        response = self.client.get("/compare?ids=1,5")
        self.assertEqual(response.status_code, 400)
        body = response.get_data(as_text=True)
        self.assertIn("categorias diferentes", body)
        self.assertIn('href="/">Voltar à seleção de produtos', body)

    def test_invalid_requests_and_missing_products(self):
        for query, status, message in [
            ("ids=1,no", 400, "identificador de produto inválido"),
            ("ids=1,1", 400, "dois a três produtos diferentes"),
            ("ids=1,2,3,4", 400, "dois a três produtos diferentes"),
            ("ids=1,2&profile=unknown", 400, "perfil de comparação disponível"),
            ("ids=1,5,999", 404, "Página não encontrada"),
        ]:
            with self.subTest(query=query):
                response = self.client.get("/compare?" + query)
                self.assertEqual(response.status_code, status)
                body = response.get_data(as_text=True)
                self.assertIn(message, body)
                self.assertIn('href="/">Voltar à seleção de produtos', body)

    def test_product_detail_and_missing_pages(self):
        detail = self.client.get("/product/1")
        self.assertEqual(detail.status_code, 200)
        self.assertIn("<h1>Phone A</h1>", detail.get_data(as_text=True))
        for path in ("/product/999", "/unknown"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertIn("<h1>Página não encontrada</h1>", response.get_data(as_text=True))

    def test_catalog_groups_products_and_hides_unavailable_featured_comparison(self):
        home = self.client.get("/").get_data(as_text=True)
        self.assertRegex(home, r"(?s)<h3>Teclados</h3>.*?Keyboard.*?</section>")
        self.assertRegex(home, r"(?s)<h3>Celulares</h3>.*?Phone A.*?Phone B.*?</section>")
        self.assertIn('data-compare-category="phone"', home)
        self.assertNotIn('data-compare-category="keyboard"', home)
        self.assertNotIn('href="/compare/acer-vs-asus"', home)
        self.assertEqual(self.client.get("/compare/acer-vs-asus").status_code, 404)
