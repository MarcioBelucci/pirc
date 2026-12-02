import unittest
from unittest.mock import patch

from sqlalchemy import create_engine

from app import app, db
from models import Product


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
                self.assertRegex(body, rf"<h2>{winner}</h2>\s*<p><strong>Maior nota final")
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
