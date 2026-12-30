"""Core Car Rental Engine managing fleet, bookings, lifecycle, invoices, and reports."""

from __future__ import annotations

from datetime import datetime
from typing import Iterable, Optional

from rental_engine import rules
from rental_engine.models import (
    AddOn,
    Booking,
    CategoryUtilisation,
    ChallanRecord,
    Customer,
    DamageReport,
    Invoice,
    RentalStatus,
    TollRecord,
    Vehicle,
    VehicleCategory,
)


class RentalEngine:
    """Self-drive car rental back-end engine (PS-044)."""

    def __init__(self) -> None:
        self.vehicles: dict[str, Vehicle] = {}
        self.customers: dict[str, Customer] = {}
        self.bookings: dict[str, Booking] = {}

    def add_vehicle(self, vehicle: Vehicle) -> None:
        self.vehicles[vehicle.vehicle_id] = vehicle

    def add_customer(self, customer: Customer) -> None:
        self.customers[customer.customer_id] = customer

    def _find_available_vehicle(
        self, category: VehicleCategory, vehicle_id: Optional[str] = None
    ) -> Vehicle:
        if vehicle_id is not None:
            if vehicle_id not in self.vehicles:
                raise KeyError(f"Unknown vehicle_id: {vehicle_id}")
            v = self.vehicles[vehicle_id]
            if v.category != category:
                raise ValueError(f"Vehicle {vehicle_id} is {v.category.value}, not {category.value}.")
            if not v.available:
                raise ValueError(f"Vehicle {vehicle_id} is currently unavailable.")
            return v

        for v in self.vehicles.values():
            if v.category == category and v.available:
                return v
        raise ValueError(f"No available vehicles in category {category.value}.")

    def quote(
        self,
        customer_id: str,
        category: VehicleCategory,
        pickup_time: datetime,
        due_time: datetime,
        addons: Iterable[AddOn] = (),
        use_loyalty: bool = False,
    ) -> dict[str, float | str]:
        """Compute a rental quote without creating a booking."""
        customer = self.customers[customer_id]
        age, _ = rules.validate_driver_eligibility(
            customer.dob, customer.licence_issue_date, pickup_time, category
        )
        duration_charge, _, breakdown = rules.calculate_duration_billing(
            category, pickup_time, due_time
        )
        addon_charge = rules.calculate_addon_charges(addons, duration_charge, pickup_time, due_time)
        young_driver_fee = rules.calculate_young_driver_fee(age, pickup_time, due_time)
        loyalty_applied = (
            rules.calculate_loyalty_redeemable(customer.loyalty_credit, duration_charge)
            if use_loyalty
            else 0.0
        )
        taxable = round(duration_charge + addon_charge + young_driver_fee - loyalty_applied, 2)
        gst = rules.calculate_gst(taxable)
        total_quote = round(taxable + gst, 2)
        deposit = rules.get_security_deposit(category)
        return {
            "category": category.value,
            "duration_breakdown": breakdown,
            "duration_charge": duration_charge,
            "addon_charge": addon_charge,
            "young_driver_fee": young_driver_fee,
            "loyalty_applied": loyalty_applied,
            "gst": gst,
            "total_quote": total_quote,
            "deposit_required": deposit,
        }

    def book(
        self,
        booking_id: str,
        customer_id: str,
        category: VehicleCategory,
        pickup_time: datetime,
        due_time: datetime,
        addons: Iterable[AddOn] = (),
        use_loyalty: bool = False,
        vehicle_id: Optional[str] = None,
    ) -> Booking:
        """Validate eligibility, reserve vehicle, and create a BOOKED rental."""
        if booking_id in self.bookings:
            raise ValueError(f"Duplicate booking_id: {booking_id}")
        customer = self.customers[customer_id]
        age, _ = rules.validate_driver_eligibility(
            customer.dob, customer.licence_issue_date, pickup_time, category
        )
        vehicle = self._find_available_vehicle(category, vehicle_id)
        addon_set = set(addons)

        duration_charge, _, breakdown = rules.calculate_duration_billing(
            category, pickup_time, due_time
        )
        addon_charge = rules.calculate_addon_charges(
            addon_set, duration_charge, pickup_time, due_time
        )
        young_driver_fee = rules.calculate_young_driver_fee(age, pickup_time, due_time)

        loyalty_applied = 0.0
        if use_loyalty and customer.loyalty_credit > 0:
            loyalty_applied = rules.calculate_loyalty_redeemable(
                customer.loyalty_credit, duration_charge
            )
            customer.loyalty_credit = round(customer.loyalty_credit - loyalty_applied, 2)

        taxable = round(duration_charge + addon_charge + young_driver_fee - loyalty_applied, 2)
        prepaid = round(taxable + rules.calculate_gst(taxable), 2)

        vehicle.available = False
        booking = Booking(
            booking_id=booking_id,
            customer_id=customer_id,
            vehicle_id=vehicle.vehicle_id,
            category=category,
            pickup_time=pickup_time,
            due_time=due_time,
            status=RentalStatus.BOOKED,
            addons=addon_set,
            duration_charge=duration_charge,
            duration_breakdown=breakdown,
            addon_charge=addon_charge,
            young_driver_fee=young_driver_fee,
            loyalty_applied=loyalty_applied,
            prepaid_amount=prepaid,
        )
        self.bookings[booking_id] = booking
        return booking

    def hold_deposit(self, booking_id: str) -> Booking:
        booking = self.bookings[booking_id]
        if booking.status != RentalStatus.BOOKED:
            raise ValueError(f"Cannot hold deposit in status {booking.status.value}.")
        booking.deposit_held = rules.get_security_deposit(booking.category)
        booking.status = RentalStatus.DEPOSIT_HELD
        return booking

    def pickup(
        self,
        booking_id: str,
        odometer_km: Optional[int] = None,
        fuel_eighths: Optional[int] = None,
    ) -> Booking:
        booking = self.bookings[booking_id]
        if booking.status == RentalStatus.BOOKED:
            self.hold_deposit(booking_id)
        elif booking.status != RentalStatus.DEPOSIT_HELD:
            raise ValueError(f"Cannot pickup in status {booking.status.value}.")

        vehicle = self.vehicles[booking.vehicle_id]
        booking.pickup_odometer_km = odometer_km if odometer_km is not None else vehicle.odometer_km
        booking.pickup_fuel_eighths = (
            fuel_eighths if fuel_eighths is not None else vehicle.fuel_eighths
        )
        booking.status = RentalStatus.ACTIVE
        return booking

    def extend(self, booking_id: str, request_time: datetime, new_due_time: datetime) -> Booking:
        booking = self.bookings[booking_id]
        if booking.status not in (RentalStatus.BOOKED, RentalStatus.DEPOSIT_HELD, RentalStatus.ACTIVE):
            raise ValueError(f"Cannot extend booking in status {booking.status.value}.")
        if new_due_time <= booking.due_time:
            raise ValueError("New due time must be after current due time.")
        if not rules.can_extend(booking.due_time, request_time):
            raise ValueError("Extension must be requested at least 2 hours before due time.")

        customer = self.customers[booking.customer_id]
        age, _ = rules.validate_driver_eligibility(
            customer.dob, customer.licence_issue_date, booking.pickup_time, booking.category
        )
        booking.due_time = new_due_time
        duration_charge, _, breakdown = rules.calculate_duration_billing(
            booking.category, booking.pickup_time, booking.due_time
        )
        booking.duration_charge = duration_charge
        booking.duration_breakdown = breakdown
        booking.addon_charge = rules.calculate_addon_charges(
            booking.addons, duration_charge, booking.pickup_time, booking.due_time
        )
        booking.young_driver_fee = rules.calculate_young_driver_fee(
            age, booking.pickup_time, booking.due_time
        )
        return booking

    def add_toll(self, booking_id: str, toll: TollRecord) -> None:
        self.bookings[booking_id].tolls.append(toll)

    def add_challan(self, booking_id: str, challan: ChallanRecord) -> None:
        self.bookings[booking_id].challans.append(challan)

    def return_vehicle(
        self,
        booking_id: str,
        return_time: datetime,
        odometer_km: int,
        fuel_eighths: int,
        damage_report: Optional[DamageReport] = None,
    ) -> Booking:
        booking = self.bookings[booking_id]
        if booking.status != RentalStatus.ACTIVE:
            raise ValueError(f"Cannot return vehicle in status {booking.status.value}.")
        if booking.pickup_odometer_km is not None and odometer_km < booking.pickup_odometer_km:
            raise ValueError("Return odometer cannot be less than pickup odometer.")

        booking.return_time = return_time
        booking.return_odometer_km = odometer_km
        booking.return_fuel_eighths = fuel_eighths
        if damage_report is not None:
            booking.damage_report = damage_report

        vehicle = self.vehicles[booking.vehicle_id]
        vehicle.odometer_km = odometer_km
        vehicle.fuel_eighths = fuel_eighths
        vehicle.available = True
        booking.status = RentalStatus.RETURNED
        return booking

    def close_rental(self, booking_id: str) -> Invoice:
        booking = self.bookings[booking_id]
        if booking.status != RentalStatus.RETURNED:
            raise ValueError(f"Cannot close rental in status {booking.status.value}.")
        assert booking.return_time is not None
        assert booking.pickup_odometer_km is not None and booking.return_odometer_km is not None
        assert booking.pickup_fuel_eighths is not None and booking.return_fuel_eighths is not None

        vehicle = self.vehicles[booking.vehicle_id]
        customer = self.customers[booking.customer_id]

        _, billed_blocks, _ = rules.calculate_duration_billing(
            booking.category, booking.pickup_time, booking.due_time
        )
        driven_km = float(booking.return_odometer_km - booking.pickup_odometer_km)
        _, extra_km, extra_km_charge = rules.calculate_km_allowance_and_charge(
            booking.category,
            billed_blocks,
            driven_km,
            AddOn.UNLIMITED_KM in booking.addons,
        )
        shortfall_litres, fuel_charge = rules.calculate_fuel_charge(
            vehicle.tank_capacity_litres,
            booking.pickup_fuel_eighths,
            booking.return_fuel_eighths,
        )
        late_minutes, late_fee = rules.calculate_late_fee(
            booking.category, booking.due_time, booking.return_time
        )
        damage_charge = rules.calculate_damage_charge(
            booking.damage_report, AddOn.CDW in booking.addons
        )
        tolls_charge, challan_charge, challan_proc_fee = rules.calculate_tolls_and_challans(
            booking.tolls, booking.challans, booking.return_time.date()
        )

        taxable_subtotal = round(
            booking.duration_charge
            + booking.addon_charge
            + booking.young_driver_fee
            - booking.loyalty_applied
            + extra_km_charge
            + fuel_charge
            + late_fee
            + damage_charge,
            2,
        )
        gst_amount = rules.calculate_gst(taxable_subtotal)
        non_taxable_subtotal = round(tolls_charge + challan_charge + challan_proc_fee, 2)
        total_invoice = round(taxable_subtotal + gst_amount + non_taxable_subtotal, 2)

        post_rental_charges = round(total_invoice - booking.prepaid_amount, 2)
        deposit_refund, balance_due = rules.settle_deposit(
            booking.deposit_held, post_rental_charges
        )

        loyalty_earned = rules.calculate_loyalty_earned(booking.duration_charge)
        customer.loyalty_credit = round(customer.loyalty_credit + loyalty_earned, 2)

        invoice = Invoice(
            booking_id=booking.booking_id,
            customer_id=booking.customer_id,
            vehicle_id=booking.vehicle_id,
            category=booking.category,
            status=RentalStatus.CLOSED,
            duration_charge=booking.duration_charge,
            duration_breakdown=booking.duration_breakdown,
            addon_charge=booking.addon_charge,
            young_driver_fee=booking.young_driver_fee,
            extra_km_charge=extra_km_charge,
            extra_km_count=extra_km,
            fuel_charge=fuel_charge,
            fuel_shortfall_litres=shortfall_litres,
            late_fee=late_fee,
            late_minutes=late_minutes,
            damage_charge=damage_charge,
            tolls_charge=tolls_charge,
            challan_charge=challan_charge,
            challan_processing_fee=challan_proc_fee,
            loyalty_applied=booking.loyalty_applied,
            loyalty_earned=loyalty_earned,
            taxable_subtotal=taxable_subtotal,
            gst_amount=gst_amount,
            non_taxable_subtotal=non_taxable_subtotal,
            total_invoice=total_invoice,
            prepaid_amount=booking.prepaid_amount,
            deposit_held=booking.deposit_held,
            deposit_refund=deposit_refund,
            balance_due=balance_due,
        )
        booking.invoice = invoice
        booking.status = RentalStatus.CLOSED
        return invoice

    def cancel(self, booking_id: str, cancel_time: datetime) -> Invoice:
        booking = self.bookings[booking_id]
        if booking.status not in (RentalStatus.BOOKED, RentalStatus.DEPOSIT_HELD):
            raise ValueError(f"Cannot cancel booking in status {booking.status.value}.")
        refund = rules.calculate_cancellation_refund(
            booking.prepaid_amount, booking.pickup_time, cancel_time, is_no_show=False
        )
        booking.cancellation_time = cancel_time
        booking.cancellation_refund = refund
        booking.status = RentalStatus.CANCELLED
        self.vehicles[booking.vehicle_id].available = True

        net_retained = round(booking.prepaid_amount - refund, 2)
        invoice = Invoice(
            booking_id=booking.booking_id,
            customer_id=booking.customer_id,
            vehicle_id=booking.vehicle_id,
            category=booking.category,
            status=RentalStatus.CANCELLED,
            duration_charge=booking.duration_charge,
            duration_breakdown=booking.duration_breakdown,
            addon_charge=booking.addon_charge,
            young_driver_fee=booking.young_driver_fee,
            extra_km_charge=0.0,
            extra_km_count=0.0,
            fuel_charge=0.0,
            fuel_shortfall_litres=0.0,
            late_fee=0.0,
            late_minutes=0,
            damage_charge=0.0,
            tolls_charge=0.0,
            challan_charge=0.0,
            challan_processing_fee=0.0,
            loyalty_applied=booking.loyalty_applied,
            loyalty_earned=0.0,
            taxable_subtotal=0.0,
            gst_amount=0.0,
            non_taxable_subtotal=0.0,
            total_invoice=net_retained,
            prepaid_amount=booking.prepaid_amount,
            deposit_held=booking.deposit_held,
            deposit_refund=booking.deposit_held,
            balance_due=0.0,
            cancellation_refund=refund,
        )
        booking.invoice = invoice
        return invoice

    def mark_no_show(self, booking_id: str) -> Invoice:
        booking = self.bookings[booking_id]
        if booking.status not in (RentalStatus.BOOKED, RentalStatus.DEPOSIT_HELD):
            raise ValueError(f"Cannot mark no-show in status {booking.status.value}.")
        booking.cancellation_refund = 0.0
        booking.status = RentalStatus.NO_SHOW
        self.vehicles[booking.vehicle_id].available = True

        invoice = Invoice(
            booking_id=booking.booking_id,
            customer_id=booking.customer_id,
            vehicle_id=booking.vehicle_id,
            category=booking.category,
            status=RentalStatus.NO_SHOW,
            duration_charge=booking.duration_charge,
            duration_breakdown=booking.duration_breakdown,
            addon_charge=booking.addon_charge,
            young_driver_fee=booking.young_driver_fee,
            extra_km_charge=0.0,
            extra_km_count=0.0,
            fuel_charge=0.0,
            fuel_shortfall_litres=0.0,
            late_fee=0.0,
            late_minutes=0,
            damage_charge=0.0,
            tolls_charge=0.0,
            challan_charge=0.0,
            challan_processing_fee=0.0,
            loyalty_applied=booking.loyalty_applied,
            loyalty_earned=0.0,
            taxable_subtotal=0.0,
            gst_amount=0.0,
            non_taxable_subtotal=0.0,
            total_invoice=booking.prepaid_amount,
            prepaid_amount=booking.prepaid_amount,
            deposit_held=booking.deposit_held,
            deposit_refund=booking.deposit_held,
            balance_due=0.0,
            cancellation_refund=0.0,
        )
        booking.invoice = invoice
        return invoice

    def fleet_utilisation_report(self) -> list[CategoryUtilisation]:
        """Compute fleet utilisation metrics per vehicle category."""
        report: list[CategoryUtilisation] = []
        for cat in VehicleCategory:
            cat_vehicles = [v for v in self.vehicles.values() if v.category == cat]
            cat_bookings = [b for b in self.bookings.values() if b.category == cat]
            completed = [b for b in cat_bookings if b.status == RentalStatus.CLOSED]
            cancelled = [b for b in cat_bookings if b.status == RentalStatus.CANCELLED]
            no_shows = [b for b in cat_bookings if b.status == RentalStatus.NO_SHOW]

            total_hours = 0.0
            for b in completed:
                end = b.return_time or b.due_time
                total_hours += max(0.0, (end - b.pickup_time).total_seconds() / 3600.0)

            revenue = sum(
                b.invoice.total_invoice for b in cat_bookings if b.invoice is not None
            )
            # Utilisation % relative to a 30-day (720h) monthly fleet capacity window
            capacity_hours = len(cat_vehicles) * 720.0
            util_pct = round((total_hours / capacity_hours) * 100.0, 2) if capacity_hours > 0 else 0.0

            report.append(
                CategoryUtilisation(
                    category=cat,
                    total_vehicles=len(cat_vehicles),
                    total_bookings=len(cat_bookings),
                    completed_bookings=len(completed),
                    cancelled_bookings=len(cancelled),
                    no_show_bookings=len(no_shows),
                    total_booked_hours=round(total_hours, 2),
                    total_revenue=round(revenue, 2),
                    utilisation_pct=util_pct,
                )
            )
        return report

    @staticmethod
    def format_invoice(inv: Invoice) -> str:
        lines = [
            f"=== INVOICE {inv.booking_id} ({inv.status.value}) ===",
            f"Customer: {inv.customer_id} | Vehicle: {inv.vehicle_id} ({inv.category.value})",
            f"Duration Charge ({inv.duration_breakdown}): INR {inv.duration_charge:,.2f}",
            f"Add-on Charges: INR {inv.addon_charge:,.2f}",
            f"Young Driver Fee: INR {inv.young_driver_fee:,.2f}",
            f"Extra Km ({inv.extra_km_count:.2f} km): INR {inv.extra_km_charge:,.2f}",
            f"Fuel Charge ({inv.fuel_shortfall_litres:.2f} L shortfall): INR {inv.fuel_charge:,.2f}",
            f"Late Fee ({inv.late_minutes} min late): INR {inv.late_fee:,.2f}",
            f"Damage Charge: INR {inv.damage_charge:,.2f}",
            f"Loyalty Applied: -INR {inv.loyalty_applied:,.2f}",
            f"Taxable Subtotal: INR {inv.taxable_subtotal:,.2f}",
            f"GST (18%): INR {inv.gst_amount:,.2f}",
            f"Tolls (0% GST): INR {inv.tolls_charge:,.2f}",
            f"Challans + Processing Fee (0% GST): INR {inv.challan_charge + inv.challan_processing_fee:,.2f}",
            f"Total Invoice: INR {inv.total_invoice:,.2f}",
            f"Prepaid Amount: INR {inv.prepaid_amount:,.2f}",
            f"Deposit Held: INR {inv.deposit_held:,.2f}",
            f"Deposit Refund: INR {inv.deposit_refund:,.2f}",
            f"Balance Due: INR {inv.balance_due:,.2f}",
            f"Cancellation Refund: INR {inv.cancellation_refund:,.2f}",
            f"Loyalty Earned: INR {inv.loyalty_earned:,.2f}",
        ]
        return "\n".join(lines)

    def format_utilisation_report(self) -> str:
        rows = self.fleet_utilisation_report()
        lines = [
            "=== FLEET UTILISATION REPORT ===",
            f"{'Category':<10} {'Fleet':>5} {'Bookings':>8} {'Closed':>6} {'Cancel':>6} {'NoShow':>6} {'Hours':>8} {'Util%':>7} {'Revenue(INR)':>14}",
        ]
        for r in rows:
            lines.append(
                f"{r.category.value:<10} {r.total_vehicles:>5} {r.total_bookings:>8} "
                f"{r.completed_bookings:>6} {r.cancelled_bookings:>6} {r.no_show_bookings:>6} "
                f"{r.total_booked_hours:>8.2f} {r.utilisation_pct:>6.2f}% {r.total_revenue:>14,.2f}"
            )
        return "\n".join(lines)
