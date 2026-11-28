import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.catalog import router as catalog_router
from app.admin import router as admin_router
from app.models import Order
from app.order_history import archive_delivered_order, prune_order_history
from app.seed import initialize_catalog

logger = logging.getLogger(__name__)

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Sushi Cafe API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(',')],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)

app.include_router(catalog_router)
app.include_router(admin_router)
uploads_dir = Path(__file__).resolve().parents[2] / 'public' / 'uploads'
uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount('/uploads', StaticFiles(directory=str(uploads_dir)), name='uploads')


@app.on_event('startup')
def seed_database():
    db = SessionLocal()
    try:
        delivered_orders = db.query(Order).filter(Order.status == 'done').all()
        for order in delivered_orders:
            archive_delivered_order(db, order, order.updated_at)
        pruned_history = prune_order_history(db)
        if delivered_orders or pruned_history:
            db.commit()
        initialize_catalog(db)
        if delivered_orders:
            logger.info('Archived %d delivered orders during startup', len(delivered_orders))
        if pruned_history:
            logger.info('Removed %d expired order history records during startup', pruned_history)
    finally:
        db.close()


@app.get('/api/health')
def health():
    return {'status': 'ok'}
