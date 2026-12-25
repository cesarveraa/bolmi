from sqlalchemy.orm import declarative_base

from bolmi_commons.db import make_engine, make_session_factory, get_db_factory
from app.core.config import settings

Base = declarative_base()
engine = make_engine(settings.database_url)
SessionLocal = make_session_factory(engine)
get_db = get_db_factory(SessionLocal)
