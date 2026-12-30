from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional


class VehicleCategory(str, Enum):
    HATCH = "HATCH"
    SEDAN = "SEDAN"
    SUV = "SUV"
    PREMIUM = "PREMIUM"


class RentalStatus(str, Enum):
    QUOTED = "QUOTED"
    BOOKED = "BOOKED"
    DEPOSIT_HELD = "DEPOSIT_HELD"
    ACTIVE = "ACTIVE"
    RETURNED = "RETURNED"
    CLOSED = "CLOSED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    NO_SHOW = "NO_SHOW"
    REJECTED = "REJECTED"
    OPEN = "OPEN"


class DamageGrade(str, Enum):
    NONE = "NONE"
    MINOR = "MINOR"
    MODERATE = "MODERATE"
    MAJOR = "MAJOR"


class DamageFlag(str, Enum):
    NONE = "NONE"
    DRUNK_DRIVING = "DRUNK_DRIVING"
    UNAUTHORISED_DRIVER = "UNAUTHORISED_DRIVER"


class AddOn(str, Enum):
    CHILD_SEAT = "CHILD_SEAT"
    EXTRA_DRIVER = "EXTRA_DRIVER"
    CDW = "CDW"
    UNLIMITED_KM = "UNLIMITED_KM"


@dataclass
class Vehicle:
    vehicle_id: str
    registration_no: str
    category: VehicleCategory
    model_name: str
    tank_capacity_litres: float
    odometer_km: int = 0
    fuel_eighths: int = 8
    available: bool = True


@dataclass
class Customer:
    customer_id: str
    name: str
    dob: date
    licence_issue_date: date
    loyalty_credit: float = 0.0


@dataclass
class TollRecord:
    toll_id: str
    amount: float
    timestamp: datetime
    plaza: str = ""
    vehicle_id: str = ""


@dataclass
class ChallanRecord:
    challan_id: str
    amount: float
    received_date: date
    reason: str = ""
    vehicle_id: str = ""
    offence_ts: Optional[datetime] = None


@dataclass
class InvoiceLine:
    rental_id: str
    line_no: int
    line_type: str
    description: str
    quantity: float
    rate: float
    amount: float
    gst_rate: float
    gst_amount: float


@dataclass
class DamageReport:
    grade: DamageGrade = DamageGrade.NONE
    estimated_cost: float = 0.0
    flags: set[DamageFlag] = field(default_factory=set)
    notes: str = ""


@dataclass
class Invoice:
    booking_id: str
    customer_id: str
    vehicle_id: str
    category: VehicleCategory
    status: RentalStatus
    duration_charge: float
    duration_breakdown: str
    addon_charge: float
    young_driver_fee: float
    extra_km_charge: float
    extra_km_count: float
    fuel_charge: float
    fuel_shortfall_litres: float
    late_fee: float
    late_minutes: int
    damage_charge: float
    tolls_charge: float
    challan_charge: float
    challan_processing_fee: float
    loyalty_applied: float
    loyalty_earned: float
    taxable_subtotal: float
    gst_amount: float
    non_taxable_subtotal: float
    total_invoice: float
    prepaid_amount: float
    deposit_held: float
    deposit_refund: float
    balance_due: float
    cancellation_refund: float = 0.0


@dataclass
class Booking:
    booking_id: str
    customer_id: str
    vehicle_id: str
    category: VehicleCategory
    pickup_time: datetime
    due_time: datetime
    status: RentalStatus = RentalStatus.BOOKED
    addons: set[AddOn] = field(default_factory=set)
    duration_charge: float = 0.0
    duration_breakdown: str = ""
    addon_charge: float = 0.0
    young_driver_fee: float = 0.0
    loyalty_applied: float = 0.0
    prepaid_amount: float = 0.0
    deposit_held: float = 0.0
    pickup_odometer_km: Optional[int] = None
    pickup_fuel_eighths: Optional[int] = None
    return_time: Optional[datetime] = None
    return_odometer_km: Optional[int] = None
    return_fuel_eighths: Optional[int] = None
    damage_report: DamageReport = field(default_factory=DamageReport)
    tolls: list[TollRecord] = field(default_factory=list)
    challans: list[ChallanRecord] = field(default_factory=list)
    cancellation_time: Optional[datetime] = None
    cancellation_refund: float = 0.0
    invoice: Optional[Invoice] = None


@dataclass
class CategoryUtilisation:
    category: VehicleCategory
    total_vehicles: int
    total_bookings: int
    completed_bookings: int
    cancelled_bookings: int
    no_show_bookings: int
    total_booked_hours: float
    total_revenue: float
    utilisation_pct: float
