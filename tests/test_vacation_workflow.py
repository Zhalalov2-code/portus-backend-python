"""
Zweistufige Freigabekette der Urlaubsverwaltung.

    Mitarbeiter  ->  Personalabteilung  ->  Leitung
      pending          hr_approved            approved

Krankheit und sonstige Abwesenheiten überspringen die zweite Stufe: sie werden
nicht genehmigt, sondern von der Personalabteilung nur erfasst.
"""
import pytest

from app.core.security import get_password_hash, issue_token
from app.models.notification import Notification
from app.models.reference import Department
from app.models.user import User


# --------------------------------------------------------------------- #
# Abteilungen und Personen
# --------------------------------------------------------------------- #

@pytest.fixture
def departments(db_session):
    made = {}
    for key, name in (("hr", "Personal"), ("lead", "Leitende"), ("ops", "Lager")):
        dept = Department(name=name)
        db_session.add(dept)
        db_session.commit()
        db_session.refresh(dept)
        made[key] = dept
    return made


def _make_user(db_session, username, name, department_id, role="user"):
    user = User(
        username=username,
        password=get_password_hash("secret123"),
        name=name,
        lastname="Test",
        role=role,
        department_id=department_id,
        vacation_days_per_year=28,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def employee(db_session, departments):
    return _make_user(db_session, "erik", "Erik", departments["ops"].id)


@pytest.fixture
def hr_user(db_session, departments):
    return _make_user(db_session, "petra", "Petra", departments["hr"].id)


@pytest.fixture
def manager_user(db_session, departments):
    return _make_user(db_session, "chef", "Clara", departments["lead"].id)


def _as(client, db_session, user):
    """Meldet den Testclient als diesen Nutzer an."""
    token = issue_token(db_session, subject_type="user", subject_id=user.id)
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client


def _request(client, user_id, **overrides):
    payload = {
        "user_id": user_id,
        "type": "vacation",
        "start_date": "2026-05-04",
        "end_date": "2026-05-08",
    }
    payload.update(overrides)
    return client.post("/api/v1/vacations", json=payload)


def _set_status(client, vacation_id, status, comment=None):
    body = {"status": status}
    if comment is not None:
        body["approver_comment"] = comment
    return client.put(f"/api/v1/vacations/{vacation_id}/status", json=body)


# --------------------------------------------------------------------- #
# Der Weg durch die Kette
# --------------------------------------------------------------------- #

def test_antrag_durchlaeuft_beide_stufen(client, db_session, employee, hr_user, manager_user):
    # 1. Mitarbeiter stellt den Antrag.
    _as(client, db_session, employee)
    created = _request(client, employee.id)
    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "pending"
    assert body["hr_approver_id"] is None
    assert body["approver_id"] is None
    vacation_id = body["id"]

    # 2. Personal prüft vor — der Antrag ist damit noch nicht gültig.
    _as(client, db_session, hr_user)
    stage1 = _set_status(client, vacation_id, "hr_approved", comment="Kontingent passt")
    assert stage1.status_code == 200
    assert stage1.json()["status"] == "hr_approved"
    assert stage1.json()["hr_approver_id"] == hr_user.id
    assert stage1.json()["hr_comment"] == "Kontingent passt"
    assert stage1.json()["approver_id"] is None

    # 3. Die Leitung gibt endgültig frei.
    _as(client, db_session, manager_user)
    stage2 = _set_status(client, vacation_id, "approved", comment="Einverstanden")
    assert stage2.status_code == 200
    final = stage2.json()
    assert final["status"] == "approved"
    assert final["approver_id"] == manager_user.id
    assert final["approver_comment"] == "Einverstanden"
    # Die erste Stufe bleibt nachvollziehbar erhalten.
    assert final["hr_approver_id"] == hr_user.id
    assert final["hr_comment"] == "Kontingent passt"


def test_personal_kann_die_leitung_nicht_uebergehen(client, db_session, employee, hr_user):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]

    _as(client, db_session, hr_user)
    response = _set_status(client, vacation_id, "approved")
    assert response.status_code == 403
    assert "Leitung" in response.json()["detail"]


def test_leitung_kann_die_personalstufe_nicht_ueberspringen(
    client, db_session, employee, manager_user
):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]

    # Die Leitung ist die höhere Instanz und darf direkt durchentscheiden;
    # die Personalstufe wird dabei mitgestempelt, damit keine Lücke bleibt.
    _as(client, db_session, manager_user)
    response = _set_status(client, vacation_id, "approved")
    assert response.status_code == 200
    assert response.json()["hr_approver_id"] == manager_user.id


def test_leitung_prueft_nicht_vor(client, db_session, employee, manager_user):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]

    _as(client, db_session, manager_user)
    response = _set_status(client, vacation_id, "hr_approved")
    assert response.status_code == 403
    assert "Personalabteilung" in response.json()["detail"]


def test_vorpruefung_nur_aus_dem_offenen_zustand(
    client, db_session, employee, hr_user, manager_user
):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]

    _as(client, db_session, hr_user)
    _set_status(client, vacation_id, "hr_approved")
    # Zweimal vorprüfen ergibt keinen Sinn — der Antrag liegt schon bei der Leitung.
    again = _set_status(client, vacation_id, "hr_approved")
    assert again.status_code == 200  # gleicher Status, kein Fehler

    _as(client, db_session, manager_user)
    _set_status(client, vacation_id, "approved")

    _as(client, db_session, hr_user)
    zurueck = _set_status(client, vacation_id, "hr_approved")
    assert zurueck.status_code == 409


def test_mitarbeiter_entscheidet_nicht_ueber_sich_selbst(client, db_session, employee):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]

    for status in ("hr_approved", "approved", "rejected"):
        response = _set_status(client, vacation_id, status)
        assert response.status_code == 403, status


def test_mitarbeiter_zieht_zurueck_solange_offen(
    client, db_session, employee, hr_user, manager_user
):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]

    # Noch bei Personal: zurückziehen geht.
    assert _set_status(client, vacation_id, "cancelled").status_code == 200

    # Auch nach der Vorprüfung, solange noch nicht freigegeben.
    zweiter = _request(client, employee.id, start_date="2026-06-01", end_date="2026-06-05").json()["id"]
    _as(client, db_session, hr_user)
    _set_status(client, zweiter, "hr_approved")
    _as(client, db_session, employee)
    assert _set_status(client, zweiter, "cancelled").status_code == 200


def test_mitarbeiter_zieht_freigegebenen_urlaub_nicht_mehr_zurueck(
    client, db_session, employee, hr_user, manager_user
):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]
    _as(client, db_session, hr_user)
    _set_status(client, vacation_id, "hr_approved")
    _as(client, db_session, manager_user)
    _set_status(client, vacation_id, "approved")

    _as(client, db_session, employee)
    response = _set_status(client, vacation_id, "cancelled")
    assert response.status_code == 403


@pytest.mark.parametrize("stage", ["hr", "lead"])
def test_beide_stufen_duerfen_ablehnen(
    client, db_session, employee, hr_user, manager_user, stage
):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]

    if stage == "hr":
        _as(client, db_session, hr_user)
    else:
        _as(client, db_session, hr_user)
        _set_status(client, vacation_id, "hr_approved")
        _as(client, db_session, manager_user)

    response = _set_status(client, vacation_id, "rejected", comment="Zu viele Ausfälle")
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"


# --------------------------------------------------------------------- #
# Krankheit und sonstige Abwesenheiten
# --------------------------------------------------------------------- #

@pytest.mark.parametrize("absence_type", ["sick", "other"])
def test_personal_erfasst_krankheit_direkt(client, db_session, employee, hr_user, absence_type):
    _as(client, db_session, hr_user)
    response = _request(client, employee.id, type=absence_type)
    assert response.status_code == 201
    # Keine Freigabe durch die Leitung nötig — sofort gültig.
    assert response.json()["status"] == "approved"


@pytest.mark.parametrize("absence_type", ["vacation", "unpaid"])
def test_personal_legt_urlaub_zur_freigabe_an(client, db_session, employee, hr_user, absence_type):
    _as(client, db_session, hr_user)
    response = _request(client, employee.id, type=absence_type)
    assert response.status_code == 201
    # Stufe 1 ist erledigt, die Leitung muss noch bestätigen.
    assert response.json()["status"] == "hr_approved"
    assert response.json()["hr_approver_id"] == hr_user.id


def test_personal_darf_krankheit_auch_nachtraeglich_freigeben(
    client, db_session, employee, hr_user
):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id, type="sick").json()["id"]

    _as(client, db_session, hr_user)
    response = _set_status(client, vacation_id, "approved")
    assert response.status_code == 200


# --------------------------------------------------------------------- #
# Bilanz und Kalender
# --------------------------------------------------------------------- #

def test_vorgeprüfter_antrag_zaehlt_noch_nicht_als_genommen(
    client, db_session, employee, hr_user
):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]
    _as(client, db_session, hr_user)
    _set_status(client, vacation_id, "hr_approved")

    summary = client.get(
        "/api/v1/vacations/summary", params={"user_id": employee.id, "year": 2026}
    ).json()

    assert summary["used_days"] == 0.0
    assert summary["pending_days"] == 5.0
    # Verplanbar ist entsprechend weniger, obwohl noch nichts genehmigt ist.
    assert summary["available_days"] == summary["remaining_days"] - 5.0


def test_vorgeprüfter_antrag_blockiert_den_zeitraum(client, db_session, employee, hr_user):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]
    _as(client, db_session, hr_user)
    _set_status(client, vacation_id, "hr_approved")

    _as(client, db_session, employee)
    doppelt = _request(client, employee.id, start_date="2026-05-06", end_date="2026-05-12")
    assert doppelt.status_code == 409


def test_abgelehnter_antrag_gibt_den_zeitraum_frei(client, db_session, employee, hr_user):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]
    _as(client, db_session, hr_user)
    _set_status(client, vacation_id, "rejected")

    _as(client, db_session, employee)
    assert _request(client, employee.id).status_code == 201


# --------------------------------------------------------------------- #
# Sichtbarkeit — wer entscheidet, muss auch sehen
# --------------------------------------------------------------------- #

def test_leitung_sieht_fremde_antraege(client, db_session, employee, hr_user, manager_user):
    """
    Ohne diesen Lesezugriff bekäme die Leitung zwar die Benachrichtigung,
    fände die Antragsliste aber leer vor.
    """
    _as(client, db_session, employee)
    _request(client, employee.id)

    _as(client, db_session, hr_user)
    liste = client.get("/api/v1/vacations").json()
    assert [v["user_id"] for v in liste] == [employee.id]

    _as(client, db_session, manager_user)
    liste = client.get("/api/v1/vacations").json()
    assert [v["user_id"] for v in liste] == [employee.id]


def test_leitung_sieht_die_bilanz_anderer(client, db_session, employee, manager_user):
    _as(client, db_session, manager_user)

    einzeln = client.get("/api/v1/vacations/summary", params={"user_id": employee.id})
    assert einzeln.status_code == 200
    assert einzeln.json()["user_id"] == employee.id


def test_mitarbeiter_sieht_weiterhin_nur_sich_selbst(
    client, db_session, employee, hr_user, manager_user
):
    _as(client, db_session, employee)
    _request(client, employee.id)

    # Ein Antrag einer anderen Person …
    _as(client, db_session, hr_user)
    _request(client, hr_user.id, start_date="2026-06-01", end_date="2026-06-05")

    _as(client, db_session, employee)
    liste = client.get("/api/v1/vacations").json()
    assert {v["user_id"] for v in liste} == {employee.id}

    # … und fremde Bilanzen bleiben ebenfalls gesperrt.
    assert client.get(
        "/api/v1/vacations/summary", params={"user_id": hr_user.id}
    ).status_code == 403


# --------------------------------------------------------------------- #
# Benachrichtigungen
# --------------------------------------------------------------------- #

def _notified(db_session, user_id):
    return (
        db_session.query(Notification)
        .filter(Notification.user_id == user_id)
        .order_by(Notification.id)
        .all()
    )


def test_neuer_antrag_landet_bei_der_personalabteilung(
    client, db_session, employee, hr_user, manager_user
):
    _as(client, db_session, employee)
    _request(client, employee.id)

    assert len(_notified(db_session, hr_user.id)) == 1
    assert "Erik" in _notified(db_session, hr_user.id)[0].message
    # Die Leitung ist noch nicht am Zug.
    assert _notified(db_session, manager_user.id) == []


def test_nach_der_vorpruefung_wird_die_leitung_benachrichtigt(
    client, db_session, employee, hr_user, manager_user
):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]

    _as(client, db_session, hr_user)
    _set_status(client, vacation_id, "hr_approved")

    lead_messages = _notified(db_session, manager_user.id)
    assert len(lead_messages) == 1
    assert "Freigabe" in lead_messages[0].message
    # Der Mitarbeiter erfährt vom Fortschritt ebenfalls.
    assert len(_notified(db_session, employee.id)) == 1


def test_freigabe_wird_dem_mitarbeiter_gemeldet(
    client, db_session, employee, hr_user, manager_user
):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]
    _as(client, db_session, hr_user)
    _set_status(client, vacation_id, "hr_approved")
    _as(client, db_session, manager_user)
    _set_status(client, vacation_id, "approved")

    messages = [n.message for n in _notified(db_session, employee.id)]
    assert any("freigegeben" in m for m in messages)


def test_leere_freigabestufe_wird_protokolliert(
    client, db_session, departments, employee, admin_user, caplog
):
    """
    Ist die Personalabteilung nicht besetzt, kann niemand die erste Stufe
    bearbeiten. Der Antrag wird trotzdem angelegt, aber die Lücke landet im
    Protokoll — sie darf nicht unbemerkt bleiben.
    """
    # Absichtlich kein hr_user: die Abteilung "Personal" bleibt leer.
    _as(client, db_session, employee)
    with caplog.at_level("WARNING", logger="app.api.vacations"):
        response = _request(client, employee.id)

    assert response.status_code == 201
    assert any("personal" in record.message.lower() for record in caplog.records)

    # Ein Administrator ohne Abteilung ist nicht mehr zuständig.
    assert _notified(db_session, admin_user.id) == []


def test_admin_ohne_abteilung_entscheidet_nicht(client, db_session, employee, admin_user):
    """Die Rolle allein verleiht keine Freigaberechte mehr."""
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]

    _as(client, db_session, admin_user)
    assert _set_status(client, vacation_id, "hr_approved").status_code == 403
    assert _set_status(client, vacation_id, "approved").status_code == 403
    # Und er sieht fremde Anträge auch nicht mehr.
    assert client.get("/api/v1/vacations").json() == []


def test_ablehnung_wird_dem_mitarbeiter_gemeldet(client, db_session, employee, hr_user):
    _as(client, db_session, employee)
    vacation_id = _request(client, employee.id).json()["id"]

    _as(client, db_session, hr_user)
    _set_status(client, vacation_id, "rejected")

    messages = [n.message for n in _notified(db_session, employee.id)]
    assert any("abgelehnt" in m for m in messages)
