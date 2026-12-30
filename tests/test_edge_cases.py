"""Explicit tests for all 8 required edge cases in PS-044."""

from datetime import date, datetime

from rental_engine import rules
from rental_engine.engine import RentalEngine
from rental_engine.models import (
    AddOn,
    ChallanRecord,
    Customer,
    DamageGrade,
    DamageReport,
    Vehicle,
    VehicleCategory,
)


def test_edge_case_1_exact_8_hours():
    # 8 hours HATCH: 8 * 120 = 960 < 1800 daily
    t0 = datetime(2026, 12, 1, 9, 0)
    t1 = datetime(2026, 12, 1, 17, 0)
    cost, blocks, _ = rules.calculate_duration_billing(VehicleCategory.HATCH, t0, t1)
    assert cost == 960.0
    assert blocks == (0, 0, 8)
    # Km allowance pro-rated: 8 * (150/24) = 50 km
    allow, _, _ = rules.calculate_km_allowance_and_charge(VehicleCategory.HATCH, blocks, 45.0, False)
    assert allow == 50.0


def test_edge_case_2_6_days_23_hours():
    # 6d 23h = 167h -> 1 week (6 * daily) = 10,800 < 7 * daily (12,600)
    t0 = datetime(2026, 12, 2, 9, 0)
    t1 = datetime(2026, 12, 9, 8, 0)
    cost, blocks, _ = rules.calculate_duration_billing(VehicleCategory.HATCH, t0, t1)
    assert cost == 10800.0
    assert blocks == (1, 0, 0)


def test_edge_case_3_return_at_exact_30_minutes_past_due():
    due = datetime(2026, 12, 1, 17, 0)
    ret = datetime(2026, 12, 1, 17, 30)
    mins, fee = rules.calculate_late_fee(VehicleCategory.HATCH, due, ret)
    assert mins == 30
    assert fee == 0.0


def test_edge_case_4_driver_turning_25_on_pickup_date():
    dob = date(2001, 12, 1)
    lic = date(2022, 6, 15)
    pickup = datetime(2026, 12, 1, 10, 0)
    age, _ = rules.validate_driver_eligibility(dob, lic, pickup, VehicleCategory.PREMIUM)
    assert age == 25
    assert rules.calculate_young_driver_fee(age, pickup, datetime(2026, 12, 2, 10, 0)) == 0.0


def test_edge_case_5_fuel_returned_7_of_8_on_40L_tank():
    litres, charge = rules.calculate_fuel_charge(40.0, 8, 7)
    assert litres == 5.0
    assert charge == 850.0  # 5 * 110 + 300


def test_edge_case_6_damage_exactly_2000_with_waiver():
    report = DamageReport(grade=DamageGrade.MODERATE, estimated_cost=2000.0)
    assert rules.calculate_damage_charge(report, has_cdw=True) == 2000.0


def test_edge_case_7_challan_received_on_day_30_after_return():
    ret_date = date(2026, 12, 9)
    day_30 = date(2027, 1, 8)
    assert (day_30 - ret_date).days == 30
    _, c_tot, c_fee = rules.calculate_tolls_and_challans(
        [], [ChallanRecord("CH01", 1000.0, day_30)], ret_date
    )
    assert c_tot == 1000.0
    assert c_fee == 200.0


def test_edge_case_8_charges_exceeding_deposit_with_loyalty_credit():
    engine = RentalEngine()
    engine.add_vehicle(Vehicle("V1", "KA01AB1002", VehicleCategory.HATCH, "i20", 40.0, 8500, 8))
    engine.add_customer(Customer("C1", "Sneha", date(1990, 3, 14), date(2012, 9, 5), loyalty_credit=500.0))

    b = engine.book(
        "B1",
        "C1",
        VehicleCategory.HATCH,
        datetime(2026, 12, 3, 9, 0),
        datetime(2026, 12, 4, 9, 0),
        use_loyalty=True,
    )
    # 20% of 1800 = 360 loyalty applied; remaining credit = 140
    assert b.loyalty_applied == 360.0
    assert engine.customers["C1"].loyalty_credit == 140.0

    engine.hold_deposit("B1")
    engine.pickup("B1", 8500, 8)
    # Return 6h late, 350 km driven (200 extra), 5/8 fuel (15L shortfall), MAJOR damage 6000
    engine.return_vehicle(
        "B1",
        datetime(2026, 12, 4, 15, 0),
        8850,
        5,
        DamageReport(DamageGrade.MAJOR, 6000.0),
    )
    inv = engine.close_rental("B1")
    assert inv.loyalty_applied == 360.0
    assert inv.deposit_held == 3000.0
    assert inv.deposit_refund == 0.0
    assert inv.balance_due > 0.0
