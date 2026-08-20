from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, Integer, Numeric, String, Date, DateTime, Text, ForeignKey
from app.core.database import Base


def utcnow() -> datetime:
    """
    Aktuelle Zeit in UTC, ohne Zeitzoneninfo.

    Die Spalten sind DATETIME ohne Zone; gespeichert wird bewusst UTC, damit
    Sommer-/Winterzeit nichts verschiebt. Nach aussen wird der Wert als UTC
    gekennzeichnet (siehe VacationOut), sonst rechnet der Client falsch um.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)

class Vacation(Base):
    __tablename__ = "vacations"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    # RESTRICT statt CASCADE: die Urlaubshistorie darf nicht mit dem
    # Mitarbeiter verschwinden — Kadrendaten haben Aufbewahrungsfristen.
    user_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True, index=True)
    type = Column(String(50), default="vacation")
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)

    # Halbe Tage am Anfang bzw. am Ende des Zeitraums.
    half_day_start = Column(Boolean, nullable=False, default=False)
    half_day_end = Column(Boolean, nullable=False, default=False)

    # Arbeitstage (Mo–Fr ohne gesetzliche Feiertage), halbe Tage abgezogen.
    # Deshalb Nachkommastelle statt Integer — `asdecimal=False` liefert float
    # statt Decimal, damit Pydantic und JSON direkt damit arbeiten können.
    days_count = Column(Numeric(5, 1, asdecimal=False), nullable=False, default=0)

    # Zweistufige Freigabe:
    #   pending      -> beantragt, liegt bei der Personalabteilung
    #   hr_approved  -> von Personal geprüft, liegt bei der Leitung
    #   approved     -> von der Leitung freigegeben, Urlaub gilt
    status = Column(String(50), default="pending", index=True)
    reason = Column(Text, nullable=True)

    # Stufe 1: Personalabteilung.
    hr_approver_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    hr_approved_at = Column(DateTime, nullable=True)
    hr_comment = Column(Text, nullable=True)

    # Stufe 2: Leitung — trägt die endgültige Entscheidung.
    approver_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approver_comment = Column(Text, nullable=True)
    approved_at = Column(DateTime, nullable=True)
    # Vertretung während der Abwesenheit.
    substitute_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    # Gelöschte Einträge werden nur ausgeblendet, nicht entfernt: wer wann was
    # gestrichen hat, muss nachvollziehbar bleiben. Alle Abfragen filtern auf
    # `deleted_at IS NULL`.
    deleted_at = Column(DateTime, nullable=True, index=True)
    deleted_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class VacationEntitlement(Base):
    """
    Urlaubsanspruch je Mitarbeiter und Jahr.

    `users.vacation_days_per_year` hält nur den heutigen Wert. Ohne diese
    Tabelle würde eine Anpassung des Anspruchs rückwirkend auch den Übertrag
    vergangener Jahre neu berechnen. Fehlt ein Eintrag, gilt der aktuelle Wert
    aus dem Benutzerprofil.
    """
    __tablename__ = "vacation_entitlements"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    year = Column(Integer, primary_key=True)
    days_per_year = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=utcnow)
