from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class Category(db.Model):
    __tablename__ = "categories"

    slug = db.Column(db.String(50), primary_key=True)
    name = db.Column(db.String(100), nullable=False)


class CategoryPlacement(db.Model):
    __tablename__ = "category_placements"

    type_slug = db.Column(db.String(50), db.ForeignKey("categories.slug"), primary_key=True)
    group_slug = db.Column(db.String(30), nullable=False)


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    price = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    score = db.Column(db.Float, nullable=True)
    affiliate_offer = db.relationship("AffiliateOffer", uselist=False, lazy="selectin")
    image = db.relationship("ProductImage", uselist=False, lazy="selectin")

    @property
    def comparison_price(self):
        if self.affiliate_offer and not self.affiliate_offer.price_confirmed:
            return None
        return self.price


class ProductImage(db.Model):
    __tablename__ = "product_images"

    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), primary_key=True)
    # Keep the existing SQLite column name for previously imported local images.
    source = db.Column("filename", db.Text, nullable=False)
    alt = db.Column(db.String(200), nullable=False)


class AffiliateOffer(db.Model):
    __tablename__ = "affiliate_offers"

    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), primary_key=True)
    url = db.Column(db.Text, nullable=True)
    price_confirmed = db.Column(db.Boolean, nullable=False, default=False)


class CatalogEntry(db.Model):
    __tablename__ = "catalog_entries"

    key = db.Column(db.String(100), primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, unique=True)


class NotebookSpecification(db.Model):
    __tablename__ = "notebook_specifications"

    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), primary_key=True)
    processor = db.Column(db.String(100))
    memory = db.Column(db.String(100))
    storage = db.Column(db.String(100))
    display = db.Column(db.String(100))
    operating_system = db.Column(db.String(100))


class ToySpecification(db.Model):
    __tablename__ = "toy_specifications"

    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), primary_key=True)
    pieces = db.Column(db.String(100))
    size = db.Column(db.String(100))
    suggested_age = db.Column(db.String(100))


class LightBulbSpecification(db.Model):
    __tablename__ = "light_bulb_specifications"

    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), primary_key=True)
    luminous_flux = db.Column(db.String(100))
    wattage = db.Column(db.String(100))
    color_temperature = db.Column(db.String(100))
    socket = db.Column(db.String(100))
    voltage = db.Column(db.String(100))


class FishingRodSpecification(db.Model):
    __tablename__ = "fishing_rod_specifications"

    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), primary_key=True)
    rod_length = db.Column(db.String(100))
    rod_action = db.Column(db.String(100))
    line_rating = db.Column(db.String(100))


class FishingReelSpecification(db.Model):
    __tablename__ = "fishing_reel_specifications"

    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), primary_key=True)
    line_capacity = db.Column(db.String(100))
    gear_ratio = db.Column(db.String(100))
    max_drag = db.Column(db.String(100))


class Listing(db.Model):
    __tablename__ = "listings"
    __table_args__ = (db.UniqueConstraint("marketplace", "external_id"),)

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    marketplace = db.Column(db.String(30), nullable=False)
    external_id = db.Column(db.String(40), nullable=False)
    observations = db.relationship(
        "PriceObservation",
        order_by=lambda: (PriceObservation.observed_at.desc(), PriceObservation.id.desc()),
        lazy="selectin",
    )


class PriceObservation(db.Model):
    __tablename__ = "price_observations"
    __table_args__ = (
        db.Index("ix_price_observations_listing_time", "listing_id", "observed_at"),
        db.CheckConstraint("amount_cents >= 0"),
    )

    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey("listings.id"), nullable=False)
    amount_cents = db.Column(db.BigInteger, nullable=False)
    currency = db.Column(db.String(3), nullable=False)
    # SQLite stores this timestamp without an offset. All observations use UTC.
    observed_at = db.Column(db.DateTime, nullable=False)
