from __future__ import annotations

import math
from datetime import date, datetime
from typing import Iterable

from rental_engine.models import (
    AddOn,
    ChallanRecord,
    DamageFlag,
    DamageGrade,
    DamageReport,
    TollRecord,
    VehicleCategory,
)

BASE_HOURLY_RATE = 120.0
BASE_DAILY_RATE = 1800.0
MAX_HOURLY_BLOCK_HOURS = 8
WEEKLY_DAYS_MULTIPLIER = 6

CATEGORY_MULTIPLIER = {
    VehicleCategory.HATCH: 1.0,
    VehicleCategory.SEDAN: 1.3,
    VehicleCategory.SUV: 1.7,
    VehicleCategory.PREMIUM: 2.5,
}

DAILY_KM_ALLOWANCE = 150.0
EXTRA_KM_RATE = {
    VehicleCategory.HATCH: 8.0,
    VehicleCategory.SEDAN: 10.0,
    VehicleCategory.SUV: 14.0,
    VehicleCategory.PREMIUM: 20.0,
}
UNLIMITED_KM_RATE_PCT = 0.20

FUEL_RATE_PER_LITRE = 110.0
REFUELLING_SERVICE_FEE = 300.0

GRACE_PERIOD_MINUTES = 30
LATE_HOURLY_CAP_HOURS = 4
LATE_PENALTY_FLAT = 500.0
EXTENSION_MIN_NOTICE_HOURS = 2.0

MIN_DRIVER_AGE = 21
MIN_LICENCE_YEARS = 1
YOUNG_DRIVER_AGE_THRESHOLD = 25
YOUNG_DRIVER_DAILY_FEE = 300.0

SECURITY_DEPOSIT = {
    VehicleCategory.HATCH: 3000.0,
    VehicleCategory.SEDAN: 5000.0,
    VehicleCategory.SUV: 8000.0,
    VehicleCategory.PREMIUM: 15000.0,
}

MINOR_DAMAGE_FLAT = 1500.0
MODERATE_DAMAGE_CAP = 10000.0
CDW_RATE_PCT = 0.12
CDW_LIABILITY_CAP = 2000.0

CHILD_SEAT_DAILY_FEE = 150.0
EXTRA_DRIVER_DAILY_FEE = 250.0

CHALLAN_WINDOW_DAYS = 30
CHALLAN_PROCESSING_FEE = 200.0
GST_RATE = 0.18
LOYALTY_EARN_PCT = 0.02
LOYALTY_MAX_REDEEM_PCT = 0.20


def money(value: float) -> float:
    return round(value, 2)


def get_category_rates(category: VehicleCategory) -> tuple[float, float, float]:
    mult = CATEGORY_MULTIPLIER[category]
    hourly = money(BASE_HOURLY_RATE * mult)
    daily = money(BASE_DAILY_RATE * mult)
    weekly = money(WEEKLY_DAYS_MULTIPLIER * daily)
    return hourly, daily, weekly


def calculate_duration_billing(
    category: VehicleCategory,
    pickup_time: datetime,
    due_time: datetime,
) -> tuple[float, tuple[int, int, int], str]:
    total_seconds = (due_time - pickup_time).total_seconds()
    if total_seconds <= 0:
        raise ValueError("Drop time must be after pickup time.")

    total_hours = math.ceil(total_seconds / 3600.0)
    hourly_rate, daily_rate, weekly_rate = get_category_rates(category)

    best_cost: float | None = None
    best_blocks = (0, 0, 0)

    max_weeks = math.ceil(total_hours / 168)
    for weeks in range(max_weeks + 1):
        rem_after_weeks = max(0, total_hours - weeks * 168)
        max_days = math.ceil(rem_after_weeks / 24)
        for days in range(max_days + 1):
            rem_hours = max(0, rem_after_weeks - days * 24)
            # Hourly blocks are only valid up to 8 hours per the tariff rules.
            if rem_hours > MAX_HOURLY_BLOCK_HOURS:
                continue
            cost = money(weeks * weekly_rate + days * daily_rate + rem_hours * hourly_rate)
            if best_cost is None or cost < best_cost:
                best_cost = cost
                best_blocks = (weeks, days, rem_hours)

    w, d, h = best_blocks
    return float(best_cost or 0.0), best_blocks, f"{w}w {d}d {h}h"


def calculate_addon_charges(
    addons: Iterable[AddOn],
    duration_charge: float,
    pickup_time: datetime,
    due_time: datetime,
) -> float:
    total_hours = math.ceil((due_time - pickup_time).total_seconds() / 3600.0)
    billable_days = max(1, math.ceil(total_hours / 24.0))
    total = 0.0
    for addon in set(addons):
        if addon == AddOn.UNLIMITED_KM:
            total += money(duration_charge * UNLIMITED_KM_RATE_PCT)
        elif addon == AddOn.CDW:
            total += money(duration_charge * CDW_RATE_PCT)
        elif addon == AddOn.CHILD_SEAT:
            total += money(billable_days * CHILD_SEAT_DAILY_FEE)
        elif addon == AddOn.EXTRA_DRIVER:
            total += money(billable_days * EXTRA_DRIVER_DAILY_FEE)
    return money(total)


def calculate_km_allowance_and_charge(
    category: VehicleCategory,
    billed_blocks: tuple[int, int, int],
    driven_km: float,
    has_unlimited_km: bool,
) -> tuple[float, float, float]:
    weeks, days, hours = billed_blocks
    total_days = weeks * 7 + days
    allowance_km = money(total_days * DAILY_KM_ALLOWANCE + hours * (DAILY_KM_ALLOWANCE / 24.0))
    if has_unlimited_km or driven_km <= allowance_km:
        return allowance_km, 0.0, 0.0
    extra_km = money(driven_km - allowance_km)
    return allowance_km, extra_km, money(extra_km * EXTRA_KM_RATE[category])


def calculate_fuel_charge(
    tank_capacity_litres: float,
    pickup_eighths: int,
    return_eighths: int,
) -> tuple[float, float]:
    if not (0 <= pickup_eighths <= 8 and 0 <= return_eighths <= 8):
        raise ValueError("Fuel gauge reading must be between 0 and 8 eighths.")
    if return_eighths >= pickup_eighths:
        return 0.0, 0.0
    shortfall_litres = money(((pickup_eighths - return_eighths) / 8.0) * tank_capacity_litres)
    return shortfall_litres, money(shortfall_litres * FUEL_RATE_PER_LITRE + REFUELLING_SERVICE_FEE)


def calculate_late_fee(
    category: VehicleCategory,
    due_time: datetime,
    return_time: datetime,
) -> tuple[int, float]:
    late_seconds = (return_time - due_time).total_seconds()
    if late_seconds <= 0:
        return 0, 0.0

    late_minutes = math.ceil(late_seconds / 60.0)
    if late_seconds <= GRACE_PERIOD_MINUTES * 60:
        return late_minutes, 0.0

    hourly_rate, daily_rate, _ = get_category_rates(category)
    started_hours = math.ceil((late_seconds - GRACE_PERIOD_MINUTES * 60) / 3600.0)
    if started_hours <= LATE_HOURLY_CAP_HOURS:
        return late_minutes, money(started_hours * hourly_rate)
    return late_minutes, money(daily_rate + LATE_PENALTY_FLAT)


def can_extend(due_time: datetime, request_time: datetime) -> bool:
    return (due_time - request_time).total_seconds() >= EXTENSION_MIN_NOTICE_HOURS * 3600.0


def _completed_years(start: date, end: date) -> int:
    return end.year - start.year - ((end.month, end.day) < (start.month, start.day))


def validate_driver_eligibility(
    dob: date,
    licence_issue_date: date,
    pickup_time: datetime,
    category: VehicleCategory,
) -> tuple[int, int]:
    pickup_date = pickup_time.date()
    age = _completed_years(dob, pickup_date)
    licence_years = _completed_years(licence_issue_date, pickup_date)

    if age < MIN_DRIVER_AGE:
        raise ValueError(f"Driver age {age} is below minimum required age {MIN_DRIVER_AGE}.")
    if licence_years < MIN_LICENCE_YEARS:
        raise ValueError(f"Licence age {licence_years}y is below minimum required {MIN_LICENCE_YEARS}y.")
    if age < YOUNG_DRIVER_AGE_THRESHOLD and category == VehicleCategory.PREMIUM:
        raise ValueError("Drivers under 25 cannot book PREMIUM vehicles.")
    return age, licence_years


def calculate_young_driver_fee(
    driver_age: int,
    pickup_time: datetime,
    due_time: datetime,
) -> float:
    if driver_age >= YOUNG_DRIVER_AGE_THRESHOLD:
        return 0.0
    total_hours = math.ceil((due_time - pickup_time).total_seconds() / 3600.0)
    billable_days = max(1, math.ceil(total_hours / 24.0))
    return money(billable_days * YOUNG_DRIVER_DAILY_FEE)


def get_security_deposit(category: VehicleCategory) -> float:
    return SECURITY_DEPOSIT[category]


def settle_deposit(deposit_held: float, charges: float) -> tuple[float, float]:
    return money(max(0.0, deposit_held - charges)), money(max(0.0, charges - deposit_held))


def calculate_damage_charge(report: DamageReport, has_cdw: bool) -> float:
    if report.grade == DamageGrade.NONE:
        return 0.0
    if report.grade == DamageGrade.MINOR:
        raw_cost = MINOR_DAMAGE_FLAT
    elif report.grade == DamageGrade.MODERATE:
        raw_cost = min(report.estimated_cost, MODERATE_DAMAGE_CAP)
    else:
        raw_cost = report.estimated_cost

    disqualified = (
        DamageFlag.DRUNK_DRIVING in report.flags
        or DamageFlag.UNAUTHORISED_DRIVER in report.flags
    )
    if has_cdw and not disqualified:
        return money(min(raw_cost, CDW_LIABILITY_CAP))
    return money(raw_cost)


def calculate_cancellation_refund(
    prepaid_amount: float,
    pickup_time: datetime,
    cancel_time: datetime,
    is_no_show: bool = False,
) -> float:
    if is_no_show:
        return 0.0
    hours_before = (pickup_time - cancel_time).total_seconds() / 3600.0
    if hours_before >= 24.0:
        return money(prepaid_amount)
    if hours_before >= 6.0:
        return money(prepaid_amount * 0.50)
    return 0.0


def calculate_tolls_and_challans(
    tolls: Iterable[TollRecord],
    challans: Iterable[ChallanRecord],
    return_date: date,
) -> tuple[float, float, float]:
    tolls_total = money(sum(t.amount for t in tolls))
    challan_total = 0.0
    processing_fees = 0.0
    for c in challans:
        if 0 <= (c.received_date - return_date).days <= CHALLAN_WINDOW_DAYS:
            challan_total += c.amount
            processing_fees += CHALLAN_PROCESSING_FEE
    return tolls_total, money(challan_total), money(processing_fees)


def calculate_gst(taxable_subtotal: float) -> float:
    return money(max(0.0, taxable_subtotal) * GST_RATE)


def calculate_loyalty_redeemable(available_credit: float, duration_charge: float) -> float:
    return money(min(max(0.0, available_credit), money(duration_charge * LOYALTY_MAX_REDEEM_PCT)))


def calculate_loyalty_earned(duration_charge: float) -> float:
    return money(duration_charge * LOYALTY_EARN_PCT)
