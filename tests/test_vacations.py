"""
Urlaubsverwaltung: Arbeitstage, Jahresgrenze, Verfall des Übertrags,
Überschneidungen und Berechtigungen.
"""
from datetime import date

import pytest

from app.api.v1.endpoints.vacations import _build_summary
from app.core.holidays import count_working_days, easter_sunday, holidays_for_year
from app.core.security import get_password_hash, issue_token
from app.models.reference import Department
from app.models.user import User
from app.models.vacation import Vacation, VacationEntitlement


# --------------------------------------------------------------------- #
# Feiertage und Arbeitstage
# --------------------------------------------------------------------- #

@pytest.mark.parametrize("year,expected", [
    (2024, date(2024, 3, 31)),
    (2025, date(2025, 4, 20)),
    (2026, date(2026, 4, 5)),
    (2027, date(2027, 3, 28)),
])
def test_easter_sunday(year, expected):
    assert easter_sunday(year) == expected


def test_hamburg_holidays_2026():
    holidays = holidays_for_year(2026, "HH")
    assert len(holidays) == 10
    assert holidays[date(2026, 5, 1)] == "Tag der Arbeit"
    assert holidays[date(2026, 5, 14)] == "Christi Himmelfahrt"
    # Seit 2018 auch in Hamburg gesetzlicher Feiertag.
    assert holidays[date(2026, 10, 31)] == "Reformationstag"
    # Diese gelten in Hamburg nicht.
    assert date(2026, 6, 4) not in holidays   # Fronleichnam
    assert date(2026, 11, 1) not in holidays  # Allerheiligen


def test_reformationstag_erst_ab_2018_in_hamburg():
    assert date(2017, 10, 31) not in holidays_for_year(2017, "HH")
    assert date(2018, 10, 31) in holidays_for_year(2018, "HH")


def test_working_days_ohne_wochenende_und_feiertage():
    # Mo–Fr
    assert count_working_days(date(2026, 5, 4), date(2026, 5, 8)) == 5.0
    # Mo–So: Samstag und Sonntag zählen nicht
    assert count_working_days(date(2026, 5, 4), date(2026, 5, 10)) == 5.0
    # 01.05.2026 ist ein Freitag und Feiertag
    assert count_working_days(date(2026, 4, 27), date(2026, 5, 1)) == 4.0
    # Nur Wochenende
    assert count_working_days(date(2026, 5, 9), date(2026, 5, 10)) == 0.0


def test_working_days_mit_halben_tagen():
    assert count_working_days(date(2026, 5, 4), date(2026, 5, 8), True, False) == 4.5
    assert count_working_days(date(2026, 5, 4), date(2026, 5, 8), True, True) == 4.0
    # Ein einzelner halber Tag darf nicht doppelt abgezogen werden.
    assert count_working_days(date(2026, 5, 4), date(2026, 5, 4), True, True) == 0.5
    # Halber Tag auf einem Samstag ändert nichts.
    assert count_working_days(date(2026, 5, 9), date(2026, 5, 12), True, False) == 2.0


# --------------------------------------------------------------------- #
# Bilanz: Übertrag und Verfall am 31.03.
# --------------------------------------------------------------------- #

class _FakeUser:
    def __init__(self, days=28):
        self.id = 1
        self.name = "Test"
        self.lastname = "Nutzer"
        self.department_id = None
        self.vacation_days_per_year = days


def _summary(used=0.0, pending=0.0, prev_used=0.0, until_deadline=0.0, year=2026, today=None):
    return _build_summary(_FakeUser(), used, pending, prev_used, until_deadline, year, today)


def test_uebertrag_vor_dem_stichtag_vollstaendig_nutzbar():
    # Vorjahr gar nichts genommen -> 28 Tage Übertrag, Stichtag noch offen.
    summary = _summary(prev_used=0.0, today=date(2026, 2, 1))
    assert summary.carryover_days == 28.0
    assert summary.carryover_expired_days == 0.0
    assert summary.total_days == 56.0


def test_uebertrag_verfaellt_nach_dem_stichtag():
    # Nach dem 31.03. bleibt nur, was bis dahin genommen wurde.
    summary = _summary(used=5.0, prev_used=0.0, until_deadline=5.0, today=date(2026, 4, 1))
    assert summary.carryover_days == 5.0
    assert summary.carryover_expired_days == 23.0
    assert summary.total_days == 33.0
    assert summary.remaining_days == 28.0


def test_uebertrag_verfaellt_komplett_ohne_urlaub_bis_maerz():
    summary = _summary(used=10.0, prev_used=0.0, until_deadline=0.0, today=date(2026, 7, 1))
    assert summary.carryover_days == 0.0
    assert summary.carryover_expired_days == 28.0
    assert summary.total_days == 28.0


def test_stichtag_wird_mitgeliefert():
    assert _summary(today=date(2026, 2, 1)).carryover_deadline == date(2026, 3, 31)


def test_offene_antraege_mindern_das_verplanbare_kontingent():
    summary = _summary(used=10.0, pending=3.0, today=date(2026, 2, 1), prev_used=28.0)
    # Vorjahr voll ausgeschöpft -> kein Übertrag.
    assert summary.carryover_days == 0.0
    assert summary.total_days == 28.0
    # Resturlaub zählt nur Genehmigtes …
    assert summary.remaining_days == 18.0
    # … verplanbar ist weniger, die offenen Anträge sind schon reserviert.
    assert summary.available_days == 15.0


def test_kein_uebertrag_vor_dem_startjahr_des_moduls():
    summary = _summary(year=2025, today=date(2025, 6, 1))
    assert summary.carryover_days == 0.0
    assert summary.carryover_from_year is None


# --------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------- #

@pytest.fixture(autouse=True)
def admin_in_leitende(db_session, admin_user):
    """
    Der Testadministrator sitzt in der Leitung.

    Die Rolle `admin` allein verleiht keine Freigaberechte mehr — wer über
    Urlaub entscheidet, gehört in die Personalabteilung oder in die Leitung.
    """
    dept = Department(name="Leitende")
    db_session.add(dept)
    db_session.commit()
    db_session.refresh(dept)
    admin_user.department_id = dept.id
    db_session.commit()
    return dept


@pytest.fixture
def department(db_session):
    dept = Department(name="Lager")
    db_session.add(dept)
    db_session.commit()
    db_session.refresh(dept)
    return dept


@pytest.fixture
def employee(db_session, department):
    user = User(
        username="mitarbeiter",
        password=get_password_hash("secret123"),
        name="Erik",
        lastname="Sommer",
        role="user",
        department_id=department.id,
        vacation_days_per_year=28,
    )
    db_session.add(user)
    
    tl = User(
        username="tl",
        password=get_password_hash("secret123"),
        name="Tom",
        lastname="Leiter",
        role="teamleiter",
        department_id=department.id,
        vacation_days_per_year=28,
    )
    db_session.add(tl)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def employee_client(client, db_session, employee):
    """Angemeldet als normaler Mitarbeiter (kein HR)."""
    token = issue_token(db_session, subject_type="user", subject_id=employee.id)
    client.headers.update({"Authorization": f"Bearer {token}"})
    yield client


def _create(client, **overrides):
    payload = {
        "user_id": overrides.pop("user_id"),
        "type": "vacation",
        "start_date": "2026-05-04",
        "end_date": "2026-05-08",
    }
    payload.update(overrides)
    return client.post("/api/v1/vacations", json=payload)


def test_feiertage_endpunkt(admin_client):
    response = admin_client.get("/api/v1/vacations/holidays", params={"year": 2026, "state": "HH"})
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 10
    assert {"date": "2026-05-01", "name": "Tag der Arbeit"} in data


def test_anlegen_zaehlt_arbeitstage_statt_kalendertage(admin_client, employee):
    # Montag bis Sonntag — nur fünf davon sind Arbeitstage.
    response = _create(admin_client, user_id=employee.id, start_date="2026-05-04", end_date="2026-05-10")
    assert response.status_code == 201
    assert response.json()["days_count"] == 5.0


def test_anlegen_zieht_feiertage_ab(admin_client, employee):
    # 14.05.2026 ist Christi Himmelfahrt (Donnerstag).
    response = _create(admin_client, user_id=employee.id, start_date="2026-05-11", end_date="2026-05-15")
    assert response.status_code == 201
    assert response.json()["days_count"] == 4.0


def test_anlegen_mit_halbem_tag(admin_client, employee):
    response = _create(
        admin_client, user_id=employee.id,
        start_date="2026-05-04", end_date="2026-05-08", half_day_start=True,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["days_count"] == 4.5
    assert body["half_day_start"] is True


def test_reiner_wochenendzeitraum_wird_abgelehnt(admin_client, employee):
    response = _create(admin_client, user_id=employee.id, start_date="2026-05-09", end_date="2026-05-10")
    assert response.status_code == 400
    assert "Arbeitstag" in response.json()["detail"]


def test_verdrehter_zeitraum_wird_abgelehnt(admin_client, employee):
    response = _create(admin_client, user_id=employee.id, start_date="2026-05-08", end_date="2026-05-04")
    assert response.status_code == 400


def test_ueberschneidung_wird_serverseitig_abgelehnt(admin_client, employee):
    assert _create(admin_client, user_id=employee.id, start_date="2026-05-04", end_date="2026-05-08").status_code == 201

    doppelt = _create(admin_client, user_id=employee.id, start_date="2026-05-06", end_date="2026-05-12")
    assert doppelt.status_code == 409
    assert "bereits eine Abwesenheit" in doppelt.json()["detail"]


def test_stornierter_zeitraum_blockiert_nicht(admin_client, employee):
    first = _create(admin_client, user_id=employee.id, start_date="2026-05-04", end_date="2026-05-08")
    vacation_id = first.json()["id"]
    admin_client.put(f"/api/v1/vacations/{vacation_id}/status", json={"status": "cancelled"})

    again = _create(admin_client, user_id=employee.id, start_date="2026-05-04", end_date="2026-05-08")
    assert again.status_code == 201


def test_bearbeiten_rechnet_die_tage_neu(admin_client, employee):
    created = _create(admin_client, user_id=employee.id, start_date="2026-05-04", end_date="2026-05-08")
    vacation_id = created.json()["id"]

    response = admin_client.put(f"/api/v1/vacations/{vacation_id}", json={"end_date": "2026-05-06"})
    assert response.status_code == 200
    assert response.json()["days_count"] == 3.0


def test_jahresuebergreifender_urlaub_wird_anteilig_gezaehlt(admin_client, employee, db_session):
    # 28.12.2026 (Mo) bis 08.01.2027 (Fr).
    response = _create(admin_client, user_id=employee.id, start_date="2026-12-28", end_date="2027-01-08")
    assert response.status_code == 201
    # Insgesamt: 28.–31.12. (Mo–Do, 25./26.12. liegen davor) + 01.01. ist Feiertag
    # -> 2026: 28., 29., 30., 31.12. = 4 Tage; 2027: 04.–08.01. = 5 Tage.
    assert response.json()["days_count"] == 9.0

    summary_2026 = admin_client.get(
        "/api/v1/vacations/summary", params={"user_id": employee.id, "year": 2026}
    ).json()
    summary_2027 = admin_client.get(
        "/api/v1/vacations/summary", params={"user_id": employee.id, "year": 2027}
    ).json()

    assert summary_2026["used_days"] == 4.0
    assert summary_2027["used_days"] == 5.0


def test_liste_findet_jahresuebergreifende_eintraege_in_beiden_jahren(admin_client, employee):
    _create(admin_client, user_id=employee.id, start_date="2026-12-28", end_date="2027-01-08")

    in_2026 = admin_client.get("/api/v1/vacations", params={"year": 2026}).json()
    in_2027 = admin_client.get("/api/v1/vacations", params={"year": 2027}).json()

    assert len(in_2026) == 1
    assert len(in_2027) == 1


# --------------------------------------------------------------------- #
# Berechtigungen
# --------------------------------------------------------------------- #

def test_mitarbeiter_stellt_eigenen_antrag_und_er_ist_offen(employee_client, employee):
    response = _create(employee_client, user_id=employee.id)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "pending"
    # Ein offener Antrag hat noch keinen Genehmiger.
    assert body["approver_id"] is None


def test_mitarbeiter_kann_status_nicht_selbst_genehmigen(employee_client, employee):
    vacation_id = _create(employee_client, user_id=employee.id).json()["id"]

    response = employee_client.put(
        f"/api/v1/vacations/{vacation_id}/status", json={"status": "approved"}
    )
    assert response.status_code == 403


def test_mitarbeiter_darf_eigenen_antrag_zurueckziehen(employee_client, employee):
    vacation_id = _create(employee_client, user_id=employee.id).json()["id"]

    response = employee_client.put(
        f"/api/v1/vacations/{vacation_id}/status", json={"status": "cancelled"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


def test_mitarbeiter_kann_nicht_fuer_andere_beantragen(employee_client, admin_user):
    response = _create(employee_client, user_id=admin_user.id)
    assert response.status_code == 403


def test_mitarbeiter_darf_genehmigten_eintrag_nicht_mehr_aendern(
    admin_client, employee, db_session, client
):
    vacation_id = _create(admin_client, user_id=employee.id).json()["id"]

    token = issue_token(db_session, subject_type="user", subject_id=employee.id)
    client.headers.update({"Authorization": f"Bearer {token}"})

    response = client.put(f"/api/v1/vacations/{vacation_id}", json={"end_date": "2026-05-06"})
    assert response.status_code == 403


def test_hr_kann_status_frei_setzen(admin_client, employee):
    vacation_id = _create(admin_client, user_id=employee.id, status="pending").json()["id"]

    response = admin_client.put(
        f"/api/v1/vacations/{vacation_id}/status",
        json={"status": "approved", "approver_comment": "Passt"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert response.json()["approver_comment"] == "Passt"


def test_hr_legt_direkt_genehmigt_an(admin_client, employee):
    response = _create(admin_client, user_id=employee.id)
    assert response.json()["status"] == "approved"


def test_unbekannter_status_wird_abgelehnt(admin_client, employee):
    vacation_id = _create(admin_client, user_id=employee.id).json()["id"]
    response = admin_client.put(f"/api/v1/vacations/{vacation_id}/status", json={"status": "quatsch"})
    assert response.status_code == 400


def test_zeitstempel_sind_als_utc_gekennzeichnet(admin_client, employee):
    """
    Ohne Zonen-Marker liest der Browser den Wert als Ortszeit und zeigt ihn im
    Sommer zwei Stunden zu früh an.
    """
    created = _create(admin_client, user_id=employee.id).json()

    assert created["created_at"].endswith("+00:00")
    # Der Eintrag der Leitung stempelt auch die Freigabe.
    assert created["approved_at"].endswith("+00:00")

    from datetime import datetime, timezone
    parsed = datetime.fromisoformat(created["created_at"])
    assert parsed.tzinfo is not None
    # Plausibel: der Zeitstempel liegt in der jüngsten Vergangenheit.
    abstand = (datetime.now(timezone.utc) - parsed).total_seconds()
    assert 0 <= abstand < 300


def test_mitarbeiter_mit_urlaubshistorie_wird_nicht_geloescht(
    admin_client, employee, db_session
):
    """
    Kadrendaten haben Aufbewahrungsfristen — das Löschen des Mitarbeiters
    dürfte seine Abwesenheiten nicht stillschweigend mitnehmen.
    """
    _create(admin_client, user_id=employee.id)

    response = admin_client.delete(f"/api/v1/users/{employee.id}")
    assert response.status_code == 409
    assert "aufbewahrt" in response.json()["detail"]

    # Der Mitarbeiter und seine Historie sind noch da.
    assert db_session.query(Vacation).filter(Vacation.user_id == employee.id).count() == 1


def test_mitarbeiter_ohne_historie_bleibt_loeschbar(admin_client, employee):
    response = admin_client.delete(f"/api/v1/users/{employee.id}")
    assert response.status_code == 200


# --------------------------------------------------------------------- #
# Löschen hinterlässt eine Spur
# --------------------------------------------------------------------- #

def test_loeschen_blendet_aus_statt_zu_entfernen(admin_client, employee, db_session, admin_user):
    vacation_id = _create(admin_client, user_id=employee.id).json()["id"]

    assert admin_client.delete(f"/api/v1/vacations/{vacation_id}").status_code == 200

    # Aus der API verschwunden …
    assert admin_client.get("/api/v1/vacations").json() == []
    # … aber der Datensatz ist samt Urheber und Zeitpunkt noch da.
    row = db_session.query(Vacation).filter(Vacation.id == vacation_id).first()
    assert row is not None
    assert row.deleted_by == admin_user.id
    assert row.deleted_at is not None


def test_geloeschter_eintrag_ist_nicht_mehr_erreichbar(admin_client, employee):
    vacation_id = _create(admin_client, user_id=employee.id).json()["id"]
    admin_client.delete(f"/api/v1/vacations/{vacation_id}")

    assert admin_client.put(
        f"/api/v1/vacations/{vacation_id}", json={"end_date": "2026-05-06"}
    ).status_code == 404
    assert admin_client.put(
        f"/api/v1/vacations/{vacation_id}/status", json={"status": "approved"}
    ).status_code == 404
    assert admin_client.delete(f"/api/v1/vacations/{vacation_id}").status_code == 404


def test_geloeschter_eintrag_zaehlt_nicht_mehr_mit(admin_client, employee):
    vacation_id = _create(admin_client, user_id=employee.id).json()["id"]
    assert admin_client.get(
        "/api/v1/vacations/summary", params={"user_id": employee.id, "year": 2026}
    ).json()["used_days"] == 5.0

    admin_client.delete(f"/api/v1/vacations/{vacation_id}")

    assert admin_client.get(
        "/api/v1/vacations/summary", params={"user_id": employee.id, "year": 2026}
    ).json()["used_days"] == 0.0
    # Und der Zeitraum ist wieder frei.
    assert _create(admin_client, user_id=employee.id).status_code == 201


# --------------------------------------------------------------------- #
# Urlaubsanspruch je Jahr
# --------------------------------------------------------------------- #

def test_uebertrag_nutzt_den_anspruch_des_vorjahres(admin_client, employee, db_session):
    """
    Wird der Anspruch angehoben, darf das den Übertrag aus dem Vorjahr nicht
    rückwirkend vergrössern.
    """
    # 2025 galten 24 Tage, davon nichts genommen -> 24 Tage Übertrag nach 2026.
    db_session.add(VacationEntitlement(user_id=employee.id, year=2025, days_per_year=24))
    employee.vacation_days_per_year = 30
    db_session.commit()

    summary = admin_client.get(
        "/api/v1/vacations/summary", params={"user_id": employee.id, "year": 2026}
    ).json()

    assert summary["base_days"] == 30  # laufendes Jahr: neuer Anspruch
    # Der erworbene Übertrag stammt aus dem Vorjahr mit dessen Anspruch. Ob er
    # zum Stichtag noch nutzbar oder schon verfallen ist, hängt vom Datum ab —
    # die Summe beider Teile ist es nicht.
    assert summary["carryover_days"] + summary["carryover_expired_days"] == 24
    assert summary["carryover_from_year"] == 2025


def test_ohne_eintrag_gilt_der_aktuelle_anspruch(admin_client, employee, db_session):
    employee.vacation_days_per_year = 26
    db_session.commit()

    summary = admin_client.get(
        "/api/v1/vacations/summary", params={"user_id": employee.id, "year": 2026}
    ).json()
    assert summary["base_days"] == 26
    # Ohne festgehaltenen Wert gilt derselbe Anspruch auch rückwirkend.
    assert summary["carryover_days"] + summary["carryover_expired_days"] == 26


def test_anspruchsaenderung_friert_die_vergangenheit_ein(admin_client, employee, db_session):
    """Die Umstellung über die Benutzerverwaltung hält alte Jahre fest."""
    employee.vacation_days_per_year = 24
    db_session.commit()

    response = admin_client.put(
        f"/api/v1/users/{employee.id}", json={"vacation_days_per_year": 30}
    )
    assert response.status_code == 200

    frozen = (
        db_session.query(VacationEntitlement)
        .filter(VacationEntitlement.user_id == employee.id, VacationEntitlement.year == 2025)
        .first()
    )
    assert frozen is not None and frozen.days_per_year == 24


def test_unveraenderter_anspruch_legt_nichts_an(admin_client, employee, db_session):
    employee.vacation_days_per_year = 28
    db_session.commit()

    admin_client.put(f"/api/v1/users/{employee.id}", json={"vacation_days_per_year": 28})

    assert db_session.query(VacationEntitlement).filter(
        VacationEntitlement.user_id == employee.id
    ).count() == 0


def test_vertretung_wird_gespeichert_und_benannt(admin_client, employee, admin_user):
    response = _create(admin_client, user_id=employee.id, substitute_id=admin_user.id)
    assert response.status_code == 201
    body = response.json()
    assert body["substitute_id"] == admin_user.id
    assert body["substitute_name"] == admin_user.name
