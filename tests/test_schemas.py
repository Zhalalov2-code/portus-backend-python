import os
import sys
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydantic import ValidationError

from datetime import date
from app.schemas.vehicle import LkwBase
from app.schemas.inventory import AdjustRequest, ConsumeRequest
from app.schemas.vacation import VacationCreate, VacationUpdate


class TestMonthDate(unittest.TestCase):
    def test_month_only_normalized(self):
        obj = LkwBase(lkw_nummer="TR-123", tuf="2026-08")
        self.assertEqual(obj.tuf.isoformat(), "2026-08-01")

    def test_full_date_kept(self):
        obj = LkwBase(lkw_nummer="TR-123", tuf="2026-08-15")
        self.assertEqual(obj.tuf.isoformat(), "2026-08-15")


class TestInventoryRequests(unittest.TestCase):
    def test_adjust_type_quantity(self):
        r = AdjustRequest(item_id=1, type="ADJUSTMENT_MINUS", quantity=Decimal("3"), comment="c")
        self.assertEqual(r.quantity_difference, Decimal("-3"))

    def test_adjust_signed_difference(self):
        r = AdjustRequest(item_id=1, quantity_difference=Decimal("5"), comment="c")
        self.assertEqual(r.quantity_difference, Decimal("5"))

    def test_consume_requires_vehicle(self):
        with self.assertRaises(ValidationError):
            ConsumeRequest(item_id=1, vehicle_type="lkw", quantity=Decimal("1"))


class TestVacationSchemas(unittest.TestCase):
    def test_vacation_create_absence_type_default(self):
        v = VacationCreate(user_id=1, start_date=date(2026, 5, 1), end_date=date(2026, 5, 5))
        self.assertEqual(v.absence_type, "urlaub")

    def test_vacation_create_custom_absence_type(self):
        v = VacationCreate(user_id=1, start_date=date(2026, 5, 1), end_date=date(2026, 5, 5), absence_type="schulung")
        self.assertEqual(v.absence_type, "schulung")

    def test_vacation_update_absence_type(self):
        u = VacationUpdate(absence_type="krank")
        self.assertEqual(u.absence_type, "krank")


if __name__ == "__main__":
    unittest.main()

