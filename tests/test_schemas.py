import os
import sys
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydantic import ValidationError

from app.schemas.vehicle import LkwBase
from app.schemas.inventory import AdjustRequest, ConsumeRequest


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


if __name__ == "__main__":
    unittest.main()
