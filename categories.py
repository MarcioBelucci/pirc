from models import Category, CategoryPlacement, Product, db


CATEGORY_GROUPS = {
    "electronics": "Eletrônicos",
    "lighting": "Iluminação",
    "fishing": "Pesca",
    "toys": "Brinquedos",
}

DEFAULT_TYPES = {
    "notebook": ("electronics", "Notebooks"),
    "phone": ("electronics", "Celulares"),
    "keyboard": ("electronics", "Teclados"),
    "videogame": ("electronics", "Videogames"),
    "light-bulb": ("lighting", "Lâmpadas"),
    "luminaire": ("lighting", "Luminárias"),
    "fishing-rod": ("fishing", "Varas"),
    "fishing-reel": ("fishing", "Molinetes"),
    "toy": ("toys", "Figuras e bonecos"),
    "toy-vehicle": ("toys", "Veículos e pistas"),
}


def product_types():
    types = dict(DEFAULT_TYPES)
    for slug in db.session.scalars(db.select(Product.category).distinct()):
        types.setdefault(slug, ("other", slug))
    for slug, name, group in db.session.execute(
        db.select(Category.slug, Category.name, CategoryPlacement.group_slug)
        .outerjoin(CategoryPlacement, CategoryPlacement.type_slug == Category.slug)
    ):
        types[slug] = (group or DEFAULT_TYPES.get(slug, ("other", ""))[0], name)
    return types


def grouped_types(types):
    groups = {label: {} for label in (*CATEGORY_GROUPS.values(), "Outros")}
    for slug, (group, name) in types.items():
        groups[CATEGORY_GROUPS.get(group, "Outros")][slug] = name
    return {label: items for label, items in groups.items() if items}
