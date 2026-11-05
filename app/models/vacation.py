from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.user import User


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

    id: Mapped[int] = mapped_column(primary_key=True, index=True, autoincrement=True)
    # RESTRICT statt CASCADE: die Urlaubshistorie darf nicht mit dem
    # Mitarbeiter verschwinden — Kadrendaten haben Aufbewahrungsfristen.
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), nullable=True, index=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Halbe Tage am Anfang bzw. am Ende des Zeitraums.
    half_day_start: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    half_day_end: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Arbeitstage (Mo–Fr ohne gesetzliche Feiertage), halbe Tage abgezogen.
    # Deshalb Nachkommastelle statt Integer — `asdecimal=False` liefert float
    # statt Decimal, damit Pydantic und JSON direkt damit arbeiten können.
    days_count: Mapped[float] = mapped_column(Numeric(5, 1, asdecimal=False), nullable=False, default=0)

    # Кастомный тип отсутствия по немецкой таблице (U, S, SA, K, UU, MS, UV, UE, IA, IP)
    absence_type: Mapped[str] = mapped_column(String(30), default="urlaub", nullable=False)

    # Zweistufige Freigabe:
    #   pending      -> beantragt, liegt bei der Personalabteilung
    #   hr_approved  -> von Personal geprüft, liegt bei der Leitung
    #   approved     -> von der Leitung freigegeben, Urlaub gilt
    status: Mapped[str] = mapped_column(String(50), default="pending", index=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Stufe 1: Personalabteilung.
    hr_approver_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    hr_approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    hr_comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Stufe 2: Leitung — trägt die endgültige Entscheidung.
    approver_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    approver_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Vertretung während der Abwesenheit.
    substitute_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    # AU / sick-note attachment (stored object name under vacation_attachments/).
    attachment_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    attachment_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Gelöschte Einträge werden nur ausgeblendet, nicht entfernt: wer wann was
    # gestrichen hat, muss nachvollziehbar bleiben. Alle Abfragen filtern auf
    # `deleted_at IS NULL`.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    deleted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    user = relationship("User", foreign_keys=[user_id], lazy="joined")
    hr_approver = relationship("User", foreign_keys=[hr_approver_id], lazy="joined")
    approver = relationship("User", foreign_keys=[approver_id], lazy="joined")
    substitute = relationship("User", foreign_keys=[substitute_id], lazy="joined")


class VacationEntitlement(Base):
    """
    Urlaubsanspruch je Mitarbeiter und Jahr.

    `users.vacation_days_per_year` hält nur den heutigen Wert. Ohne diese
    Tabelle würde eine Anpassung des Anspruchs rückwirkend auch den Übertrag
    vergangener Jahre neu berechnen. Fehlt ein Eintrag, gilt der aktuelle Wert
    aus dem Benutzerprofil.

    `carryover_days` / `carryover_deadline`, wenn gesetzt, überschreiben die
    automatisch berechneten Übertragswerte (HR-Korrektur).
    """
    __tablename__ = "vacation_entitlements"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    year: Mapped[int] = mapped_column(primary_key=True)
    days_per_year: Mapped[int] = mapped_column(nullable=False)
    carryover_days: Mapped[float | None] = mapped_column(Numeric(5, 1, asdecimal=False), nullable=True)
    carryover_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
