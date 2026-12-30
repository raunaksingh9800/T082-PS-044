"""Unit tests for Business Rules BR-01 through BR-11."""

from datetime import date, datetime

import pytest

from rental_engine import rules
from rental_engine.models import (
    AddOn,
    ChallanRecord,
    DamageFlag,
    DamageGrade,
    DamageReport,
    TollRecord,
    VehicleCategory,
)


def test_br01_duration_billing_multipliers_and_blocks():
    # 1 day HATCH = 1800, SEDAN = 2340, SUV = 3060, PREMIUM = 4500
    t0 = datetime(2026, 12, 1, 9, 0)
    t1 = datetime(2026, 12, 2, 9, 0)
    assert rules.calculate_duration_billing(VehicleCategory.HATCH, t0, t1)[0] == 1800.0
    assert rules.calculate_duration_billing(VehicleCategory.SEDAN, t0, t1)[0] == 2340.0
    assert rules.calculate_duration_billing(VehicleCategory.SUV, t0, t1)[0] == 3060.0
    assert rules.calculate_duration_billing(VehicleCategory.PREMIUM, t0, t1)[0] == 4500.0

    # 9 hours cannot use hourly (cap 8h) -> 1 day
    t9 = datetime(2026, 12, 1, 18, 0)
    cost, blocks, _ = rules.calculate_duration_billing(VehicleCategory.HATCH, t0, t9)
    assert cost == 1800.0
    assert blocks == (0, 1, 0)


def test_br02_km_allowance_and_unlimited_km():
    # 1 day = 150 km allowance; 200 km driven -> 50 extra km * 8 = 400
    allow, extra, charge = rules.calculate_km_allowance_and_charge(
        VehicleCategory.HATCH, (0, 1, 0), 200.0, False
    )
    assert allow == 150.0
    assert extra == 50.0
    assert charge == 400.0

    # Unlimited km waives extra km
    allow2, extra2, charge2 = rules.calculate_km_allowance_and_charge(
        VehicleCategory.PREMIUM, (0, 1, 0), 500.0, True
    )
    assert allow2 == 150.0
    assert extra2 == 0.0
    assert charge2 == 0.0


def test_br03_fuel_policy_full_to_full_and_excess():
    # Shortfall: 8/8 -> 6/8 on 40L tank = 10L * 110 + 300 = 1400
    litres, charge = rules.calculate_fuel_charge(40.0, 8, 6)
    assert litres == 10.0
    assert charge == 1400.0

    # Excess fuel is not credited
    litres_ex, charge_ex = rules.calculate_fuel_charge(40.0, 6, 8)
    assert litres_ex == 0.0
    assert charge_ex == 0.0


def test_br04_late_return_and_extension_notice():
    due = datetime(2026, 12, 2, 9, 0)
    # 1h 15m late -> 45m after 30m grace -> 1 started hour = 120 (HATCH)
    mins, fee1 = rules.calculate_late_fee(VehicleCategory.HATCH, due, datetime(2026, 12, 2, 10, 15))
    assert mins == 75
    assert fee1 == 120.0

    # 5h late -> 4h30m after grace (>4h) -> 1 day + 500 = 2300
    _, fee_over4 = rules.calculate_late_fee(VehicleCategory.HATCH, due, datetime(2026, 12, 2, 14, 0))
    assert fee_over4 == 2300.0

    # Extension notice >= 2h vs < 2h
    assert rules.can_extend(due, datetime(2026, 12, 2, 7, 0)) is True
    assert rules.can_extend(due, datetime(2026, 12, 2, 7, 1)) is False


def test_br05_driver_eligibility_and_young_driver_fee():
    pickup = datetime(2026, 12, 1, 9, 0)
    # Under 21 rejected
    with pytest.raises(ValueError, match="below minimum required age"):
        rules.validate_driver_eligibility(date(2006, 1, 1), date(2024, 1, 1), pickup, VehicleCategory.HATCH)

    # Licence < 1 year rejected
    with pytest.raises(ValueError, match="Licence age"):
        rules.validate_driver_eligibility(date(2000, 1, 1), date(2026, 5, 1), pickup, VehicleCategory.HATCH)

    # Under 25 cannot book PREMIUM
    with pytest.raises(ValueError, match="PREMIUM"):
        rules.validate_driver_eligibility(date(2003, 1, 1), date(2023, 1, 1), pickup, VehicleCategory.PREMIUM)

    # Under 25 pays 300/day
    assert rules.calculate_young_driver_fee(23, pickup, datetime(2026, 12, 3, 9, 0)) == 600.0


def test_br06_security_deposit_and_settlement():
    assert rules.get_security_deposit(VehicleCategory.HATCH) == 3000.0
    assert rules.get_security_deposit(VehicleCategory.SEDAN) == 5000.0
    assert rules.get_security_deposit(VehicleCategory.SUV) == 8000.0
    assert rules.get_security_deposit(VehicleCategory.PREMIUM) == 15000.0

    assert rules.settle_deposit(3000.0, 1200.0) == (1800.0, 0.0)
    assert rules.settle_deposit(3000.0, 4500.0) == (0.0, 1500.0)


def test_br07_damage_grades_and_cdw_disqualification():
    assert rules.calculate_damage_charge(DamageReport(DamageGrade.MINOR, 500.0), False) == 1500.0
    assert rules.calculate_damage_charge(DamageReport(DamageGrade.MODERATE, 15000.0), False) == 10000.0
    assert rules.calculate_damage_charge(DamageReport(DamageGrade.MAJOR, 25000.0), True) == 2000.0

    # Disqualified by DRUNK_DRIVING or UNAUTHORISED_DRIVER
    drunk = DamageReport(DamageGrade.MAJOR, 25000.0, {DamageFlag.DRUNK_DRIVING})
    assert rules.calculate_damage_charge(drunk, True) == 25000.0
    unauth = DamageReport(DamageGrade.MODERATE, 8000.0, {DamageFlag.UNAUTHORISED_DRIVER})
    assert rules.calculate_damage_charge(unauth, True) == 8000.0


def test_br08_cancellation_and_no_show():
    pickup = datetime(2026, 12, 10, 9, 0)
    assert rules.calculate_cancellation_refund(1000.0, pickup, datetime(2026, 12, 9, 9, 0)) == 1000.0
    assert rules.calculate_cancellation_refund(1000.0, pickup, datetime(2026, 12, 9, 20, 0)) == 500.0
    assert rules.calculate_cancellation_refund(1000.0, pickup, datetime(2026, 12, 10, 5, 0)) == 0.0
    assert rules.calculate_cancellation_refund(1000.0, pickup, pickup, is_no_show=True) == 0.0


def test_br09_tolls_and_challans():
    ret_date = date(2026, 12, 9)
    tolls = [TollRecord("T1", 120.0, datetime(2026, 12, 5, 10, 0))]
    challans = [
        ChallanRecord("CH1", 1000.0, date(2027, 1, 8)),  # Day 30 -> included
        ChallanRecord("CH2", 500.0, date(2027, 1, 9)),   # Day 31 -> excluded
    ]
    t_tot, c_tot, c_fee = rules.calculate_tolls_and_challans(tolls, challans, ret_date)
    assert t_tot == 120.0
    assert c_tot == 1000.0
    assert c_fee == 200.0


def test_br10_and_br11_gst_and_loyalty():
    assert rules.calculate_gst(1000.0) == 180.0
    assert rules.calculate_loyalty_earned(1800.0) == 36.0
    # Up to 20% of 1800 = 360
    assert rules.calculate_loyalty_redeemable(500.0, 1800.0) == 360.0
    assert rules.calculate_loyalty_redeemable(200.0, 1800.0) == 200.0
