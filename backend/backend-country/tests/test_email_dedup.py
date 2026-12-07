"""Tests de l'anti-duplication des emails d'alerte (app.email_service).

Règle : une même alerte n'est jamais envoyée deux fois au même destinataire.
Délai de 6 h : la même cause (dedup_key) n'est pas renvoyée au même destinataire.
L'envoi réel (`_deliver`) est remplacé par un espion qui enregistre les appels.
"""
from datetime import timedelta

import pytest
from sqlalchemy import text

from app import alerts, config, crud, email_service, models
from app.database import ensure_alert_dedup_index
from conftest import make_warehouse


@pytest.fixture()
def outbox(monkeypatch):
    """Capture les emails « envoyés » : liste de (destinataire, objet)."""
    sent = []
    monkeypatch.setattr(email_service, "_deliver",
                        lambda to, subject, body, message_id: sent.append((to, subject)))
    return sent


def _alert(db, wh, dedup_key="temperature:w-br-1"):
    return crud.create_alert(db, type="temperature", severity="high", warehouse=wh,
                             lot_id=None, message="msg", dedup_key=dedup_key)


def test_nouvelle_alerte_envoie_un_email_au_responsable(db_session, outbox):
    wh = make_warehouse(db_session)

    alert = _alert(db_session, wh)

    assert outbox == [(config.CONFIG["manager_email"], outbox[0][1])]
    notifs = crud.get_alert_notifications(db_session, alert.id)
    assert [(n.recipient, n.status) for n in notifs] == [(config.CONFIG["manager_email"], "sent")]
    assert notifs[0].sent_at is not None


def test_mesures_repetees_hors_seuil_un_seul_email(db_session, outbox):
    wh = make_warehouse(db_session)

    for temp in (40.0, 41.0, 39.5, 42.0):
        alerts.evaluate_measurement(db_session, wh, temperature=temp, humidity=55.0)

    assert len(outbox) == 1


def test_renotifier_la_meme_alerte_n_envoie_rien(db_session, outbox):
    """Rejeu (redémarrage, double appel, réplica) : aucun second envoi."""
    wh = make_warehouse(db_session)
    alert = _alert(db_session, wh)

    second = email_service.notify_alert(db_session, alert)
    third = email_service.notify_alert(db_session, alert)

    assert second == [] and third == []
    assert len(outbox) == 1
    assert db_session.query(models.AlertNotification).count() == 1


def test_destinataires_dupliques_fusionnes(db_session, outbox, monkeypatch):
    """Le même destinataire listé plusieurs fois (casse/espaces) ne reçoit qu'un email."""
    manager = config.CONFIG["manager_email"]
    monkeypatch.setattr(config, "ALERT_EXTRA_RECIPIENTS",
                        [f"  {manager.upper()} ", "qualite@futurekawa.com",
                         "Qualite@FutureKawa.com"])
    wh = make_warehouse(db_session)

    _alert(db_session, wh)

    recipients = [to for to, _ in outbox]
    assert recipients == [manager, "qualite@futurekawa.com"]


def test_destinataire_ajoute_apres_coup_recoit_l_alerte_une_fois(db_session, outbox,
                                                                  monkeypatch):
    """Rejouer une alerte ne renvoie qu'aux destinataires qui ne l'ont pas encore eue."""
    wh = make_warehouse(db_session)
    alert = _alert(db_session, wh)
    monkeypatch.setattr(config, "ALERT_EXTRA_RECIPIENTS", ["direction@futurekawa.com"])

    email_service.notify_alert(db_session, alert)
    email_service.notify_alert(db_session, alert)

    assert [to for to, _ in outbox] == [config.CONFIG["manager_email"],
                                        "direction@futurekawa.com"]


def test_echec_smtp_trace_et_pas_de_renvoi(db_session, monkeypatch):
    """Au plus une fois : un envoi en échec est tracé et n'est pas retenté."""
    calls = []

    def boom(to, subject, body, message_id):
        calls.append(to)
        raise OSError("SMTP indisponible")

    monkeypatch.setattr(email_service, "_deliver", boom)
    wh = make_warehouse(db_session)
    alert = _alert(db_session, wh)
    email_service.notify_alert(db_session, alert)

    assert len(calls) == 1
    notif = crud.get_alert_notifications(db_session, alert.id)[0]
    assert notif.status == "failed"
    assert "SMTP indisponible" in notif.error


def test_meme_cause_moins_de_6h_apres_n_est_pas_renvoyee(db_session, outbox):
    """Alerte résolue puis recréée dans le délai : pas de second email (tracé skipped)."""
    wh = make_warehouse(db_session)
    first = _alert(db_session, wh)
    crud.resolve_alert(db_session, first.id)

    second = _alert(db_session, wh)

    assert second.id != first.id
    assert len(outbox) == 1
    notif = crud.get_alert_notifications(db_session, second.id)[0]
    assert notif.status == "skipped"
    assert first.id in notif.error


def test_meme_cause_apres_le_delai_est_renvoyee(db_session, outbox):
    """Au-delà de 6 h depuis le dernier envoi, la même cause est de nouveau notifiée."""
    wh = make_warehouse(db_session)
    first = _alert(db_session, wh)
    notif = crud.get_alert_notifications(db_session, first.id)[0]
    notif.sent_at = notif.sent_at - timedelta(hours=7)
    db_session.commit()
    crud.resolve_alert(db_session, first.id)

    _alert(db_session, wh)

    assert len(outbox) == 2


def test_autre_cause_n_est_pas_bloquee_par_le_delai(db_session, outbox):
    """Le délai est par cause : une alerte humidité part même juste après une température."""
    wh = make_warehouse(db_session)
    _alert(db_session, wh, dedup_key="temperature:w-br-1")
    _alert(db_session, wh, dedup_key="humidity:w-br-1")

    assert len(outbox) == 2


def test_delai_desactive_renvoie_apres_resolution(db_session, outbox, monkeypatch):
    monkeypatch.setattr(config, "ALERT_EMAIL_COOLDOWN_HOURS", 0)
    wh = make_warehouse(db_session)
    first = _alert(db_session, wh)
    crud.resolve_alert(db_session, first.id)

    _alert(db_session, wh)

    assert len(outbox) == 2


def test_index_unique_bloque_deux_alertes_actives_meme_cause(db_session, outbox):
    """Course simulée : le contrôle applicatif est contourné, la base refuse le doublon."""
    wh = make_warehouse(db_session)
    _alert(db_session, wh)

    duplicate = models.Alert(
        id="BR-AL-race", type="temperature", severity="high", country="brazil",
        warehouse_id=wh.id, warehouse_name=wh.name, lot_id=None, message="msg",
        status="active", dedup_key="temperature:w-br-1",
    )
    db_session.add(duplicate)
    with pytest.raises(Exception):
        db_session.commit()
    db_session.rollback()

    assert db_session.query(models.Alert).count() == 1
    assert len(outbox) == 1


def test_create_alert_perdant_la_course_n_envoie_pas_d_email(db_session, outbox,
                                                            monkeypatch):
    """Si l'insertion échoue sur l'index unique, create_alert renvoie None sans email."""
    wh = make_warehouse(db_session)
    _alert(db_session, wh)

    # Simule une course : la vérification préalable ne voit pas l'alerte existante.
    real_query = db_session.query

    class _NoExisting:
        def __init__(self, q):
            self._q = q

        def filter(self, *a, **k):
            return self

        def first(self):
            return None

    monkeypatch.setattr(db_session, "query",
                        lambda *a, **k: _NoExisting(real_query(*a, **k))
                        if a and a[0] is models.Alert else real_query(*a, **k))

    assert _alert(db_session, wh) is None
    monkeypatch.undo()
    assert db_session.query(models.Alert).count() == 1
    assert len(outbox) == 1


def test_index_anti_doublon_ajoute_sur_base_existante(db_session):
    """Migration douce : l'index est (re)créé de façon idempotente."""
    bind = db_session.get_bind()
    assert ensure_alert_dedup_index(bind) is True
    assert ensure_alert_dedup_index(bind) is True
    with bind.connect() as conn:
        names = [r[0] for r in conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='index'"))]
    assert "uq_alerts_active_dedup_key" in names


def test_suppression_lot_nettoie_les_notifications(db_session, outbox):
    from conftest import make_lot
    wh = make_warehouse(db_session)
    make_lot(db_session, "FK-BR-OLD-9", days_ago=400)
    alerts.evaluate_lots_age(db_session)
    assert db_session.query(models.AlertNotification).count() == 1

    crud.delete_lot(db_session, "FK-BR-OLD-9")

    assert db_session.query(models.AlertNotification).count() == 0
    assert wh is not None


def test_route_historique_des_envois(client, db_session, outbox):
    wh = make_warehouse(db_session)
    alert = _alert(db_session, wh)

    resp = client.get(f"/alerts/{alert.id}/notifications")

    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["recipient"] == config.CONFIG["manager_email"]
    assert body[0]["status"] == "sent"


# ─── Jeton interne (seul le central peut appeler le backend pays) ────────────
def test_jeton_interne_exige_si_configure(client, monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_API_TOKEN", "s3cret")

    assert client.get("/lots").status_code == 401
    assert client.get("/lots", headers={"X-Internal-Token": "mauvais"}).status_code == 401
    assert client.get("/lots", headers={"X-Internal-Token": "s3cret"}).status_code == 200
    # La sonde de santé Docker reste publique.
    assert client.get("/health").status_code == 200
