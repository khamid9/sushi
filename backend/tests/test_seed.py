import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import AppSetting, Category, Product
from app.seed import CATALOG_SEED_MARKER, initialize_catalog


class CatalogSeedTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            'sqlite://',
            connect_args={'check_same_thread': False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_initial_catalog_is_seeded_once(self):
        initialize_catalog(self.db)
        self.assertEqual(self.db.query(Category).count(), 3)
        self.assertEqual(self.db.query(Product).count(), 16)
        self.assertIsNotNone(self.db.get(AppSetting, CATALOG_SEED_MARKER))

    def test_existing_admin_catalog_is_not_changed_on_startup(self):
        category = Category(name='Своя категория', is_active=True, sort_order=99)
        self.db.add(category)
        self.db.flush()
        product = Product(
            category_id=category.id,
            name='Товар из админки',
            description='Актуальное описание',
            price=777,
            weight='1 шт.',
            image_url='https://example.test/image.webp',
            is_available=False,
        )
        self.db.add(product)
        self.db.commit()

        initialize_catalog(self.db)

        self.db.refresh(category)
        self.db.refresh(product)
        self.assertEqual(self.db.query(Category).count(), 1)
        self.assertEqual(self.db.query(Product).count(), 1)
        self.assertTrue(category.is_active)
        self.assertEqual(product.price, 777)
        self.assertEqual(product.description, 'Актуальное описание')
        self.assertEqual(product.image_url, 'https://example.test/image.webp')
        self.assertFalse(product.is_available)
        self.assertIsNotNone(self.db.get(AppSetting, CATALOG_SEED_MARKER))

    def test_catalog_deleted_after_seed_is_not_recreated(self):
        initialize_catalog(self.db)
        self.db.query(Product).delete()
        self.db.query(Category).delete()
        self.db.commit()

        initialize_catalog(self.db)

        self.assertEqual(self.db.query(Category).count(), 0)
        self.assertEqual(self.db.query(Product).count(), 0)


if __name__ == '__main__':
    unittest.main()
