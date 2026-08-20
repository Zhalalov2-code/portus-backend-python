"""
Einmalige Umrechnung: days_count von Kalendertagen auf Arbeitstage.

Voraussetzung: migrations/2026_vacations_working_days.sql ist eingespielt.

    python migrations/recalc_vacation_days.py           # Vorschau, ändert nichts
    python migrations/recalc_vacation_days.py --apply   # schreibt die neuen Werte
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.holidays import count_working_days  # noqa: E402
from app.models.vacation import Vacation  # noqa: E402


def main() -> int:
    apply_changes = "--apply" in sys.argv

    session = SessionLocal()
    try:
        rows = session.execute(select(Vacation).order_by(Vacation.id)).scalars().all()

        print(f"{'ID':<6} {'Von':<12} {'Bis':<12} {'alt':>8} {'neu':>8}")
        print("-" * 50)

        changed = 0
        unchanged = 0

        for vacation in rows:
            new_days = count_working_days(
                vacation.start_date,
                vacation.end_date,
                bool(vacation.half_day_start),
                bool(vacation.half_day_end),
            )
            old_days = float(vacation.days_count or 0)

            if abs(old_days - new_days) < 0.001:
                unchanged += 1
                continue

            print(
                f"{vacation.id:<6} {str(vacation.start_date):<12} "
                f"{str(vacation.end_date):<12} {old_days:>8.1f} {new_days:>8.1f}"
            )
            changed += 1

            if apply_changes:
                vacation.days_count = new_days

        if apply_changes:
            session.commit()

        print("-" * 50)
        verb = "aktualisiert" if apply_changes else "würden sich ändern"
        print(f"{len(rows)} Einträge geprüft, {unchanged} unverändert, {changed} {verb}.")

        if not apply_changes and changed:
            print("\nZum Schreiben erneut mit --apply aufrufen.")

        return 0
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
