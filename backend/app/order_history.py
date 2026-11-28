from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models import DailyOrderSummary, Order, OrderHistory

HISTORY_RETENTION_DAYS = 90
BUSINESS_TIMEZONE = ZoneInfo('Asia/Bishkek')


def utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def business_date_for(timestamp: datetime) -> date:
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(BUSINESS_TIMEZONE).date()


def archive_delivered_order(db: Session, order: Order, delivered_at: datetime | None = None) -> None:
    delivered_at = delivered_at or utc_now_naive()
    if delivered_at.tzinfo is not None:
        delivered_at = delivered_at.astimezone(timezone.utc).replace(tzinfo=None)

    if db.get(OrderHistory, order.id) is None:
        amount = order.total or Decimal('0.00')
        db.add(OrderHistory(
            id=order.id,
            phone=order.phone,
            address=order.address,
            total=amount,
            delivered_at=delivered_at,
        ))
        db.flush()

        values = {
            'business_date': business_date_for(delivered_at),
            'order_count': 1,
            'revenue': amount,
        }
        dialect = db.get_bind().dialect.name
        if dialect == 'sqlite':
            statement = sqlite_insert(DailyOrderSummary).values(**values)
        elif dialect == 'postgresql':
            statement = postgresql_insert(DailyOrderSummary).values(**values)
        else:
            raise RuntimeError(f'Unsupported database dialect for order statistics: {dialect}')

        statement = statement.on_conflict_do_update(
            index_elements=[DailyOrderSummary.business_date],
            set_={
                'order_count': DailyOrderSummary.order_count + 1,
                'revenue': DailyOrderSummary.revenue + statement.excluded.revenue,
            },
        )
        db.execute(statement)

    db.delete(order)


def prune_order_history(db: Session, now: datetime | None = None) -> int:
    cutoff = (now or utc_now_naive()) - timedelta(days=HISTORY_RETENTION_DAYS)
    return db.query(OrderHistory).filter(OrderHistory.delivered_at < cutoff).delete(synchronize_session=False)


def summarize_revenue(db: Session, today: date | None = None) -> dict[str, dict[str, int | float]]:
    today = today or datetime.now(BUSINESS_TIMEZONE).date()
    month_start = today.replace(day=1)

    def totals(start: date | None = None, end: date | None = None) -> dict[str, int | float]:
        query = db.query(
            func.coalesce(func.sum(DailyOrderSummary.order_count), 0),
            func.coalesce(func.sum(DailyOrderSummary.revenue), 0),
        )
        if start is not None:
            query = query.filter(DailyOrderSummary.business_date >= start)
        if end is not None:
            query = query.filter(DailyOrderSummary.business_date <= end)
        order_count, revenue = query.one()
        return {'order_count': int(order_count), 'revenue': float(revenue)}

    return {
        'today': totals(today, today),
        'month': totals(month_start, today),
        'all_time': totals(),
    }
