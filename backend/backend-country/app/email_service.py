"""Envoi des emails d'alerte. Mode démo console si SMTP non configuré.

Anti-duplication des envois : chaque couple (alerte, destinataire) est d'abord
RÉSERVÉ dans la table `alert_notifications` (contrainte UNIQUE), puis l'email
est envoyé. Si la réservation existe déjà (rejeu, appel concurrent, réplica…),
l'envoi est ignoré : une même alerte n'est jamais envoyée deux fois au même
destinataire. Sémantique « au plus une fois » : un envoi en échec est tracé
(`status = failed`) mais n'est pas renvoyé automatiquement.

Délai de répit (ALERT_EMAIL_COOLDOWN_HOURS, 6 h par défaut) : si la MÊME cause
(même `dedup_key` : entrepôt + type, ou lot) a déjà été envoyée à ce
destinataire dans ce délai, la nouvelle alerte n'est pas renvoyée par email
(ex. alerte résolue puis recréée peu après). L'envoi est tracé `status = skipped`.
"""
import hashlib
import smtplib
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from email.utils import formatdate

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import config, models


def normalize_email(address: str) -> str:
    return (address or "").strip().lower()


def alert_recipients() -> list[str]:
    """Destinataires des alertes du pays : responsable + extras, sans doublon."""
    seen, out = set(), []
    for addr in [config.CONFIG["manager_email"], *config.ALERT_EXTRA_RECIPIENTS]:
        norm = normalize_email(addr)
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def _message_id(alert_id: str, recipient: str) -> str:
    """Message-ID déterministe : un client mail fusionne aussi d'éventuels doublons."""
    digest = hashlib.sha256(f"{alert_id}|{recipient}".encode()).hexdigest()[:16]
    return f"<{alert_id}.{digest}@futurekawa.alerts>"


def _deliver(to_addr: str, subject: str, body: str, message_id: str):
    """Envoie réellement un email (lève une exception en cas d'échec SMTP)."""
    if not config.SMTP_HOST:
        # Mode démo : on affiche l'email dans la console.
        print("\n" + "=" * 60)
        print("[EMAIL DÉMO] (SMTP non configuré)")
        print(f"  À      : {to_addr}")
        print(f"  Objet  : {subject}")
        print(f"  Corps  : {body}")
        print("=" * 60 + "\n", flush=True)
        return

    msg = MIMEText(body, _charset="utf-8")
    msg["Subject"] = subject
    msg["From"] = config.SMTP_FROM
    msg["To"] = to_addr
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = message_id

    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10) as server:
        if config.SMTP_USE_TLS:
            server.starttls()
        if config.SMTP_USER:
            server.login(config.SMTP_USER, config.SMTP_PASSWORD)
        server.sendmail(config.SMTP_FROM, [to_addr], msg.as_string())
    print(f"[EMAIL] Envoyé à {to_addr} : {subject}", flush=True)


def _reserve(db: Session, alert_id: str, recipient: str):
    """Réserve l'envoi (alerte, destinataire). Renvoie None si déjà réservé."""
    notif = models.AlertNotification(alert_id=alert_id, recipient=recipient,
                                     status="pending")
    db.add(notif)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    return notif


def _recently_sent(db: Session, alert: models.Alert, recipient: str):
    """Dernier envoi réussi de la même cause à ce destinataire dans le délai de répit."""
    if config.ALERT_EMAIL_COOLDOWN_HOURS <= 0:
        return None
    since = datetime.now(timezone.utc) - timedelta(hours=config.ALERT_EMAIL_COOLDOWN_HOURS)
    return (db.query(models.AlertNotification)
            .join(models.Alert, models.Alert.id == models.AlertNotification.alert_id)
            .filter(models.Alert.dedup_key == alert.dedup_key,
                    models.Alert.id != alert.id,
                    models.AlertNotification.recipient == recipient,
                    models.AlertNotification.status == "sent",
                    models.AlertNotification.sent_at >= since)
            .order_by(models.AlertNotification.sent_at.desc())
            .first())


def notify_alert(db: Session, alert: models.Alert) -> list[str]:
    """Envoie l'alerte à chaque destinataire au plus une fois.

    Renvoie la liste des destinataires effectivement notifiés lors de cet appel.
    """
    subject = (f"[FutureKawa {config.CONFIG['name']}] "
               f"Alerte {alert.type} ({alert.severity})")
    body = (f"{alert.message}\n"
            f"Entrepôt : {alert.warehouse_name}\n"
            f"Responsable : {config.CONFIG['manager']}\n"
            f"Référence alerte : {alert.id}")

    sent = []
    for recipient in alert_recipients():
        notif = _reserve(db, alert.id, recipient)
        if notif is None:
            print(f"[EMAIL] Doublon évité : alerte {alert.id} déjà envoyée à {recipient}",
                  flush=True)
            continue
        previous = _recently_sent(db, alert, recipient)
        if previous is not None:
            notif.status = "skipped"
            notif.error = (f"Délai de {config.ALERT_EMAIL_COOLDOWN_HOURS:g} h : même cause déjà "
                           f"envoyée (alerte {previous.alert_id})")
            db.commit()
            print(f"[EMAIL] Non renvoyé à {recipient} : {alert.dedup_key} déjà notifié il y a "
                  f"moins de {config.ALERT_EMAIL_COOLDOWN_HOURS:g} h", flush=True)
            continue
        try:
            _deliver(recipient, subject, body, _message_id(alert.id, recipient))
            notif.status = "sent"
            notif.sent_at = datetime.now(timezone.utc)
            sent.append(recipient)
        except Exception as exc:  # noqa: BLE001
            notif.status = "failed"
            notif.error = str(exc)[:500]
            print(f"[EMAIL] Échec d'envoi à {recipient} ({exc}). Objet: {subject}", flush=True)
        db.commit()
    return sent
