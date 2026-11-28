import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.admin import require_admin, router
from app.database import Base, get_db
from app.models import DailyOrderSummary, Order, OrderHistory, OrderItem
from app.order_history import (
    archive_delivered_order,
    business_date_for,
    prune_order_history,
    summarize_revenue,
    utc_now_naive,
)


class OrderHistoryTests(unittest.TestCase):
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

    def make_order(self, order_id, total):
        order = Order(
            id=order_id,
            customer_name='Тестовый клиент',
            phone='+996 555 000 000',
            address='г. Ош, тестовый адрес',
            total=total,
        )
        order.items.append(OrderItem(
            order_id=order_id,
            product_id=None,
            name='Тестовый товар',
            price=total,
            quantity=1,
        ))
        self.db.add(order)
        self.db.flush()
        return order

    def test_delivery_keeps_only_summary_and_updates_daily_revenue(self):
        order = self.make_order('order-1', Decimal('250.00'))
        delivered_at = datetime(2026, 1, 1, 18, 30)

        archive_delivered_order(self.db, order, delivered_at)
        self.db.commit()

        history = self.db.get(OrderHistory, 'order-1')
        daily = self.db.get(DailyOrderSummary, date(2026, 1, 2))
        self.assertIsNone(self.db.get(Order, 'order-1'))
        self.assertIsNone(self.db.query(OrderItem).filter_by(order_id='order-1').first())
        self.assertEqual(history.phone, '+996 555 000 000')
        self.assertEqual(history.address, 'г. Ош, тестовый адрес')
        self.assertEqual(history.total, Decimal('250.00'))
        self.assertEqual(daily.order_count, 1)
        self.assertEqual(daily.revenue, Decimal('250.00'))

    def test_revenue_stats_aggregate_daily_summaries(self):
        self.db.add_all([
            DailyOrderSummary(business_date=date(2026, 4, 12), order_count=2, revenue=Decimal('600.00')),
            DailyOrderSummary(business_date=date(2026, 4, 11), order_count=1, revenue=Decimal('200.00')),
            DailyOrderSummary(business_date=date(2026, 3, 31), order_count=3, revenue=Decimal('900.00')),
        ])
        self.db.commit()

        stats = summarize_revenue(self.db, date(2026, 4, 12))

        self.assertEqual(stats['today'], {'order_count': 2, 'revenue': 600.0})
        self.assertEqual(stats['month'], {'order_count': 3, 'revenue': 800.0})
        self.assertEqual(stats['all_time'], {'order_count': 6, 'revenue': 1700.0})

    def test_expired_details_are_pruned_but_lifetime_totals_remain(self):
        self.db.add(OrderHistory(
            id='old-order',
            phone='+996 555 000 000',
            address='Старый адрес',
            total=Decimal('300.00'),
            delivered_at=datetime(2026, 1, 1),
        ))
        self.db.add(DailyOrderSummary(
            business_date=date(2026, 1, 1),
            order_count=1,
            revenue=Decimal('300.00'),
        ))
        self.db.commit()

        deleted = prune_order_history(self.db, datetime(2026, 4, 2))
        self.db.commit()

        self.assertEqual(deleted, 1)
        self.assertIsNone(self.db.get(OrderHistory, 'old-order'))
        self.assertEqual(summarize_revenue(self.db, date(2026, 4, 2))['all_time'], {
            'order_count': 1,
            'revenue': 300.0,
        })

    def test_archiving_same_order_twice_does_not_double_count(self):
        delivered_at = datetime(2026, 2, 1, 12)
        daily_date = business_date_for(delivered_at)
        self.db.add(OrderHistory(
            id='order-duplicate',
            phone='+996 555 000 000',
            address='г. Ош',
            total=Decimal('100.00'),
            delivered_at=delivered_at,
        ))
        self.db.add(DailyOrderSummary(
            business_date=daily_date,
            order_count=1,
            revenue=Decimal('100.00'),
        ))
        order = self.make_order('order-duplicate', Decimal('100.00'))
        self.db.commit()

        archive_delivered_order(self.db, order, delivered_at + timedelta(minutes=1))
        self.db.commit()

        stats = summarize_revenue(self.db, daily_date)
        self.assertEqual(stats['all_time'], {'order_count': 1, 'revenue': 100.0})
        self.assertEqual(self.db.query(OrderHistory).count(), 1)

    def test_history_api_returns_only_requested_page_and_aggregated_stats(self):
        now = utc_now_naive()
        self.db.add_all([
            OrderHistory(
                id=f'order-{index}',
                phone='+996 555 000 000',
                address=f'г. Ош, дом {index}',
                total=Decimal('100.00'),
                delivered_at=now - timedelta(minutes=index),
            )
            for index in range(25)
        ])
        self.db.add(DailyOrderSummary(
            business_date=business_date_for(now),
            order_count=25,
            revenue=Decimal('2500.00'),
        ))
        self.db.commit()

        app = FastAPI()
        app.include_router(router)

        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[require_admin] = lambda: {'sub': 'admin'}

        with TestClient(app) as client:
            response = client.get('/api/admin/orders/history', params={'page': 2, 'page_size': 20})

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['total'], 25)
        self.assertEqual(payload['page'], 2)
        self.assertEqual(payload['page_size'], 20)
        self.assertEqual(len(payload['items']), 5)
        self.assertEqual(payload['today'], {'order_count': 25, 'revenue': 2500.0})
        self.assertEqual(payload['all_time'], {'order_count': 25, 'revenue': 2500.0})


if __name__ == '__main__':
    unittest.main()
