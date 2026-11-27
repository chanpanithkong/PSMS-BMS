from datetime import date, timedelta
import unittest
from maturity import maturity_condition


class MaturityTests(unittest.TestCase):
    def test_boundaries(self):
        maturity = date(2027, 3, 31)
        for delta, grace, expected in [(-1,7,"CURRENT"),(0,7,"MATURED"),(1,7,"GRACE"),(7,7,"GRACE"),(8,7,"OVERDUE"),(1,0,"OVERDUE")]:
            with self.subTest(delta=delta, grace=grace):
                self.assertEqual(maturity_condition(maturity + timedelta(days=delta), maturity, grace), expected)
