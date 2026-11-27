import unittest
from decimal import Decimal as D, ROUND_HALF_EVEN, ROUND_DOWN
from datetime import date, timedelta
from calculations import interest, rounded, allocate, overdue, renew_amount, month_maturity


class SRSExamples(unittest.TestCase):
    def test_e01_to_e09(self):
        start = date(2027, 3, 1)
        leap = date(2028, 2, 1)
        cases = [
            ("E1","M1",start,45,".36",{},"22.19"),
            ("E2","M2",start,45,".03",{},"22.50"),
            ("E3","M3",start,45,".03",{},"30"),
            ("E4","M4",start,10,".03",{},"15"),
            ("E5","M4",start,10,".03",{"prorate":True},"5"),
            ("E6","M2",start,0,".03",{"minimum_days":15},"7.50"),
            ("E7","M1",leap,30,".36",{"actual_actual":True},"14.75"),
            ("E8","M1",leap,30,".36",{},"14.79"),
            ("E9","M1",date(2027,12,17),30,".36",{"actual_actual":True},"14.77"),
        ]
        for name,method,start,days,rate,options,expected in cases:
            with self.subTest(example=name):
                value = interest(D(500), D(rate), start, start + timedelta(days=days), method, **options)
                self.assertEqual(rounded(value,D(".01")),D(expected))

    def test_e10_to_e12(self):
        start = date(2027,3,1)
        payment_date = date(2027,3,21)
        end = date(2027,4,15)
        due = interest(D(500),D(".03"),start,payment_date,"M2")
        parts = allocate(D(100),{"interest":due,"principal":D(500)},["interest","principal"])
        principal = D(500) - parts["principal"]
        self.assertEqual(principal,D(410))
        self.assertEqual(principal + interest(principal,D(".03"),payment_date,end,"M2"),D("420.25"))
        self.assertEqual(D(500) + interest(D(500),D(".03"),start,end,"M2") + overdue(D(500),D(".001"),date(2027,4,7),end),D("526.50"))

    def test_e13_to_e18(self):
        self.assertEqual(renew_amount(D(500),D(15),D(2),D(0)),(D(17),D(500)))
        self.assertEqual(renew_amount(D(500),D(15),D(2),D(100)),(D(117),D(400)))
        self.assertEqual(renew_amount(D(500),D(15),D(0),D(0),capitalize=True),(D(0),D(515)))
        charge = interest(D(1250000),D(".03"),date(2027,3,1),date(2027,3,18),"M2")
        self.assertEqual(charge,D(21250))
        self.assertEqual(rounded(charge,D(100)),D(21300))
        self.assertEqual(rounded(D("12.345"),D(".01")),D("12.35"))
        for mode in [ROUND_HALF_EVEN,ROUND_DOWN]:
            self.assertEqual(rounded(D("12.345"),D(".01"),mode),D("12.34"))
        for year,day in [(2027,28),(2028,29)]:
            self.assertEqual(month_maturity(date(year,1,31),1),date(year,2,day))
