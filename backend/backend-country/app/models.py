"""Tables SQLAlchemy (une base par pays)."""
from datetime import datetime, timezone

from sqlalchemy import (Column, DateTime, Float, ForeignKey, Index, Integer, String,
                        UniqueConstraint, text)

from .database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Warehouse(Base):
    __tablename__ = "warehouses"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    country = Column(String, nullable=False, index=True)
    location = Column(String, nullable=False)
    exploitation = Column(String, nullable=False)
    current_temp = Column(Float, nullable=False, default=0.0)
    current_humidity = Column(Float, nullable=False, default=0.0)


class Lot(Base):
    __tablename__ = "lots"

    id = Column(String, primary_key=True)
    warehouse_id = Column(String, ForeignKey("warehouses.id"), nullable=False, index=True)
    country = Column(String, nullable=False, index=True)
    exploitation = Column(String, nullable=False)
    stored_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String, nullable=False, default="conforme")  # conforme|alerte|perime|expedie
    weight = Column(Integer, nullable=False)
    variety = Column(String, nullable=False)
    grade = Column(String, nullable=False)


class Measurement(Base):
    __tablename__ = "measurements"

    id = Column(Integer, primary_key=True, autoincrement=True)
    warehouse_id = Column(String, ForeignKey("warehouses.id"), nullable=False, index=True)
    temperature = Column(Float, nullable=False)
    humidity = Column(Float, nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(String, primary_key=True)
    type = Column(String, nullable=False)       # temperature|humidity|lot_age
    severity = Column(String, nullable=False)   # critical|high|medium|low
    country = Column(String, nullable=False, index=True)
    warehouse_id = Column(String, nullable=False)
    warehouse_name = Column(String, nullable=False)
    lot_id = Column(String, nullable=True)
    message = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    status = Column(String, nullable=False, default="active")  # active|resolved
    dedup_key = Column(String, nullable=False, index=True)

    __table_args__ = (
        # Anti-duplication atomique : au plus UNE alerte active par cause, même si
        # deux traitements concurrents (threads / réplicas) évaluent la même mesure.
        Index("uq_alerts_active_dedup_key", "dedup_key", unique=True,
              postgresql_where=text("status = 'active'"),
              sqlite_where=text("status = 'active'")),
    )


class AlertNotification(Base):
    """Registre des emails d'alerte (anti-duplication des envois).

    La contrainte UNIQUE (alert_id, recipient) garantit qu'une même alerte n'est
    jamais envoyée deux fois au même destinataire : la ligne est réservée AVANT
    l'envoi, un second essai échoue donc sur la contrainte et n'envoie rien.
    """
    __tablename__ = "alert_notifications"

    id = Column(Integer, primary_key=True, autoincrement=True)
    alert_id = Column(String, ForeignKey("alerts.id", ondelete="CASCADE"),
                      nullable=False, index=True)
    recipient = Column(String, nullable=False)  # email normalisé (minuscules)
    status = Column(String, nullable=False, default="pending")  # pending|sent|failed|skipped
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    error = Column(String, nullable=True)

    __table_args__ = (
        UniqueConstraint("alert_id", "recipient", name="uq_alert_notification_recipient"),
    )
