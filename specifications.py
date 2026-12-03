from models import FishingReelSpecification, FishingRodSpecification, LightBulbSpecification, NotebookSpecification, ToySpecification


SPECIFICATIONS = {
    "notebook": (NotebookSpecification, {
        "processor": "Processador",
        "memory": "Memória RAM",
        "storage": "Armazenamento",
        "display": "Tela",
        "operating_system": "Sistema operacional",
    }),
    "toy": (ToySpecification, {
        "pieces": "Quantidade de peças",
        "size": "Tamanho",
        "suggested_age": "Faixa etária indicada",
    }),
    "light-bulb": (LightBulbSpecification, {
        "luminous_flux": "Fluxo luminoso",
        "wattage": "Potência",
        "color_temperature": "Temperatura de cor",
        "socket": "Soquete",
        "voltage": "Tensão",
    }),
    "fishing-rod": (FishingRodSpecification, {
        "rod_length": "Comprimento",
        "rod_action": "Ação",
        "line_rating": "Faixa de linha",
    }),
    "fishing-reel": (FishingReelSpecification, {
        "line_capacity": "Capacidade de linha",
        "gear_ratio": "Relação de recolhimento",
        "max_drag": "Freio máximo",
    }),
}
