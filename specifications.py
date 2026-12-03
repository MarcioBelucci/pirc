from models import NotebookSpecification, ToySpecification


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
}
