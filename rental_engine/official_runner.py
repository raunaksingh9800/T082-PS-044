from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from typing import Optional

from rental_engine import rules
from rental_engine.models import (
    AddOn,
    ChallanRecord,
    Customer,
    DamageFlag,
    DamageGrade,
    DamageReport,
    InvoiceLine,
    TollRecord,
    Vehicle,
    VehicleCategory,
)


@dataclass
class OfficialRental:
    rental_id: str
    booked_ts: datetime
    customer_id: str
    category: VehicleCategory
    pickup_ts: datetime
    due_ts: datetime
    addons: list[AddOn] = field(default_factory=list)
    status: str = "OPEN"
    vehicle_id: str = ""
    actual_pickup_ts: Optional[datetime] = None
    pickup_odometer_km: int = 0
    pickup_fuel_eighths: int = 8
    return_ts: Optional[datetime] = None
    return_odometer_km: int = 0
    return_fuel_eighths: int = 8
    damage_grade: DamageGrade = DamageGrade.NONE
    damage_estimate: float = 0.0
    damage_flags: set[DamageFlag] = field(default_factory=set)
    cancel_ts: Optional[datetime] = None
    deposit_held: float = 0.0
    loyalty_applied: float = 0.0
    loyalty_earned: float = 0.0
    driver_age: int = 25
    challans: list[ChallanRecord] = field(default_factory=list)


class OfficialDataPackRunner:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.categories: dict[str, dict[str, float]] = {}
        self.addons_cfg: dict[str, tuple[str, float]] = {}
        self.vehicles: dict[str, Vehicle] = {}
        self.customers: dict[str, Customer] = {}
        self.fastag_tolls: list[TollRecord] = []
        self.challans_master: dict[str, ChallanRecord] = {}
        self.rentals: dict[str, OfficialRental] = {}
        self.invoice_lines_out: list[InvoiceLine] = []
        self.invoice_summary_out: list[dict[str, str]] = []
        self.utilisation_out: list[dict[str, str]] = []
        self._load_all()

    def _load_all(self) -> None:
        with (self.data_dir / "categories.csv").open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                self.categories[r["category"].strip().upper()] = {
                    "hourly_rate": float(r["hourly_rate"]),
                    "daily_rate": float(r["daily_rate"]),
                    "weekly_rate": float(r["weekly_rate"]),
                    "extra_km_rate": float(r["extra_km_rate"]),
                    "km_allowance_per_day": float(r["km_allowance_per_day"]),
                    "deposit": float(r["deposit"]),
                }

        with (self.data_dir / "addons.csv").open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                self.addons_cfg[r["addon"].strip().upper()] = (
                    r["pricing"].strip(),
                    float(r["value"]),
                )

        with (self.data_dir / "vehicles.csv").open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                vid = r["vehicle_id"].strip()
                self.vehicles[vid] = Vehicle(
                    vehicle_id=vid,
                    registration_no=r["reg_no"].strip(),
                    category=VehicleCategory(r["category"].strip().upper()),
                    model_name=r["model"].strip(),
                    tank_capacity_litres=float(r["tank_capacity_l"]),
                )

        with (self.data_dir / "customers.csv").open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                cid = r["customer_id"].strip()
                self.customers[cid] = Customer(
                    customer_id=cid,
                    name=r["full_name"].strip(),
                    dob=date.fromisoformat(r["date_of_birth"].strip()),
                    licence_issue_date=date.fromisoformat(r["licence_issue_date"].strip()),
                    loyalty_credit=float(r["loyalty_credit"]),
                )

        with (self.data_dir / "fastag_log.csv").open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                self.fastag_tolls.append(
                    TollRecord(
                        toll_id=r["toll_id"].strip(),
                        vehicle_id=r["vehicle_id"].strip(),
                        timestamp=datetime.fromisoformat(r["toll_ts"].strip()),
                        plaza=r["plaza"].strip(),
                        amount=float(r["amount"]),
                    )
                )

        with (self.data_dir / "challans.csv").open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                chid = r["challan_id"].strip()
                self.challans_master[chid] = ChallanRecord(
                    challan_id=chid,
                    vehicle_id=r["vehicle_id"].strip(),
                    offence_ts=datetime.fromisoformat(r["offence_ts"].strip()),
                    reason=r["offence"].strip(),
                    amount=float(r["amount"]),
                    received_date=date.fromisoformat(r["received_date"].strip()),
                )

    def _rejected_summary(self, rental_id: str) -> dict[str, str]:
        return {
            "rental_id": rental_id,
            "status": "REJECTED",
            "duration_blocks": "0W+0D+0H",
            "duration_charge": "0.00",
            "addon_charge": "0.00",
            "extra_km": "0.00",
            "extra_km_charge": "0.00",
            "fuel_charge": "0.00",
            "late_charge": "0.00",
            "damage_charge": "0.00",
            "tolls": "0.00",
            "challans": "0.00",
            "loyalty_applied": "0.00",
            "taxable_total": "0.00",
            "gst_total": "0.00",
            "invoice_total": "0.00",
            "deposit": "0.00",
            "deposit_refund": "0.00",
            "balance_due": "0.00",
            "loyalty_earned": "0.00",
        }

    def _compute_invoice(self, r: OfficialRental) -> tuple[list[InvoiceLine], dict[str, str]]:
        if r.status == "REJECTED":
            return [], self._rejected_summary(r.rental_id)

        dur_charge, blocks, _ = rules.calculate_duration_billing(
            r.category, r.pickup_ts, r.due_ts
        )
        w, d, h = blocks
        blocks_str = f"{w}W+{d}D+{h}H"
        total_hours = math.ceil((r.due_ts - r.pickup_ts).total_seconds() / 3600.0)
        billable_days = max(1, math.ceil(total_hours / 24.0))

        lines: list[InvoiceLine] = []

        def add_line(ltype: str, desc: str, qty: float, rate: float, amt: float, gst_r: float) -> None:
            lines.append(
                InvoiceLine(
                    rental_id=r.rental_id,
                    line_no=len(lines) + 1,
                    line_type=ltype,
                    description=desc,
                    quantity=qty,
                    rate=rate,
                    amount=rules.money(amt),
                    gst_rate=rules.money(gst_r * 100.0),
                    gst_amount=rules.money(amt * gst_r),
                )
            )

        if r.status == "CANCELLED" and r.cancel_ts is not None:
            addon_total = rules.calculate_addon_charges(r.addons, dur_charge, r.pickup_ts, r.due_ts)
            yd_fee = rules.calculate_young_driver_fee(r.driver_age, r.pickup_ts, r.due_ts)
            pre_tax = rules.money(dur_charge + addon_total + yd_fee)
            refund_amt = rules.calculate_cancellation_refund(pre_tax, r.pickup_ts, r.cancel_ts)
            retained = rules.money(pre_tax - refund_amt)
            if retained > 0:
                add_line("CANCELLATION", "Cancellation retention fee", 1.0, retained, retained, rules.GST_RATE)
            gst_tot = rules.money(sum(l.gst_amount for l in lines))
            inv_tot = rules.money(retained + gst_tot)
            return lines, {
                "rental_id": r.rental_id,
                "status": "CANCELLED",
                "duration_blocks": blocks_str,
                "duration_charge": f"{dur_charge:.2f}",
                "addon_charge": f"{addon_total:.2f}",
                "extra_km": "0.00",
                "extra_km_charge": "0.00",
                "fuel_charge": "0.00",
                "late_charge": "0.00",
                "damage_charge": "0.00",
                "tolls": "0.00",
                "challans": "0.00",
                "loyalty_applied": "0.00",
                "taxable_total": f"{retained:.2f}",
                "gst_total": f"{gst_tot:.2f}",
                "invoice_total": f"{inv_tot:.2f}",
                "deposit": f"{r.deposit_held:.2f}",
                "deposit_refund": f"{r.deposit_held:.2f}",
                "balance_due": "0.00",
                "loyalty_earned": "0.00",
            }

        add_line("DURATION", f"{r.category.value} rental ({blocks_str})", 1.0, dur_charge, dur_charge, rules.GST_RATE)

        addon_total = 0.0
        for addon in r.addons:
            pricing, val = self.addons_cfg[addon.value]
            if pricing == "per_day":
                amt = rules.money(billable_days * val)
                add_line("ADDON", f"{addon.value} ({billable_days}d)", float(billable_days), val, amt, rules.GST_RATE)
            else:
                amt = rules.money(dur_charge * (val / 100.0))
                add_line("ADDON", f"{addon.value} ({val:.1f}%)", 1.0, amt, amt, rules.GST_RATE)
            addon_total = rules.money(addon_total + amt)

        yd_fee = rules.calculate_young_driver_fee(r.driver_age, r.pickup_ts, r.due_ts)
        if yd_fee > 0:
            add_line("YOUNG_DRIVER", f"Young driver fee ({billable_days}d)", float(billable_days), rules.YOUNG_DRIVER_DAILY_FEE, yd_fee, rules.GST_RATE)

        if r.loyalty_applied > 0:
            add_line("LOYALTY", "Loyalty credit redeemed", 1.0, -r.loyalty_applied, -r.loyalty_applied, rules.GST_RATE)

        extra_km = extra_km_charge = fuel_charge = late_charge = damage_charge = tolls_total = challans_total = 0.0

        if r.status == "COMPLETED" and r.return_ts is not None:
            driven_km = float(max(0, r.return_odometer_km - r.pickup_odometer_km))
            _, extra_km, extra_km_charge = rules.calculate_km_allowance_and_charge(
                r.category, blocks, driven_km, AddOn.UNLIMITED_KM in r.addons
            )
            if extra_km_charge > 0:
                rate = self.categories[r.category.value]["extra_km_rate"]
                add_line("EXTRA_KM", "Extra kilometres", extra_km, rate, extra_km_charge, rules.GST_RATE)

            veh = self.vehicles[r.vehicle_id]
            shortfall_l, fuel_tot = rules.calculate_fuel_charge(
                veh.tank_capacity_litres, r.pickup_fuel_eighths, r.return_fuel_eighths
            )
            if shortfall_l > 0:
                fuel_cost = rules.money(shortfall_l * rules.FUEL_RATE_PER_LITRE)
                add_line("FUEL", f"Fuel shortfall ({shortfall_l:.2f} L)", shortfall_l, rules.FUEL_RATE_PER_LITRE, fuel_cost, rules.GST_RATE)
                add_line("REFUEL_FEE", "Refuelling service fee", 1.0, rules.REFUELLING_SERVICE_FEE, rules.REFUELLING_SERVICE_FEE, rules.GST_RATE)
                fuel_charge = fuel_tot

            _, late_tot = rules.calculate_late_fee(r.category, r.due_ts, r.return_ts)
            if late_tot > 0:
                late_secs = (r.return_ts - r.due_ts).total_seconds()
                started_hrs = math.ceil((late_secs - 1800) / 3600.0)
                if started_hrs <= 4:
                    hr_rate = self.categories[r.category.value]["hourly_rate"]
                    add_line("LATE", f"Late return ({started_hrs}h)", float(started_hrs), hr_rate, late_tot, rules.GST_RATE)
                else:
                    day_rate = self.categories[r.category.value]["daily_rate"]
                    add_line("LATE", "Late return (>4h, 1 day)", 1.0, day_rate, day_rate, rules.GST_RATE)
                    add_line("LATE_PENALTY", "Late return penalty", 1.0, rules.LATE_PENALTY_FLAT, rules.LATE_PENALTY_FLAT, rules.GST_RATE)
                late_charge = late_tot

            damage_charge = rules.calculate_damage_charge(
                DamageReport(r.damage_grade, r.damage_estimate, r.damage_flags),
                AddOn.CDW in r.addons,
            )
            if damage_charge > 0:
                add_line("DAMAGE", f"Damage ({r.damage_grade.value})", 1.0, damage_charge, damage_charge, rules.GST_RATE)

            start_t = r.actual_pickup_ts or r.pickup_ts
            for t in self.fastag_tolls:
                if t.vehicle_id == r.vehicle_id and start_t <= t.timestamp <= r.return_ts:
                    tolls_total = rules.money(tolls_total + t.amount)
                    add_line("TOLL", f"FASTag {t.plaza}", 1.0, t.amount, t.amount, 0.0)

            ret_date = r.return_ts.date()
            for c in r.challans:
                if 0 <= (c.received_date - ret_date).days <= rules.CHALLAN_WINDOW_DAYS:
                    challans_total = rules.money(challans_total + c.amount + rules.CHALLAN_PROCESSING_FEE)
                    add_line("CHALLAN", f"Challan {c.challan_id} ({c.reason})", 1.0, c.amount, c.amount, 0.0)
                    add_line("CHALLAN_FEE", f"Challan processing fee ({c.challan_id})", 1.0, rules.CHALLAN_PROCESSING_FEE, rules.CHALLAN_PROCESSING_FEE, 0.0)

        taxable_total = rules.money(sum(l.amount for l in lines if l.gst_rate > 0))
        gst_total = rules.calculate_gst(taxable_total)
        non_taxable = rules.money(sum(l.amount for l in lines if l.gst_rate == 0))
        invoice_total = rules.money(taxable_total + gst_total + non_taxable)
        deposit_refund, balance_due = rules.settle_deposit(r.deposit_held, invoice_total)

        return lines, {
            "rental_id": r.rental_id,
            "status": r.status,
            "duration_blocks": blocks_str,
            "duration_charge": f"{dur_charge:.2f}",
            "addon_charge": f"{addon_total:.2f}",
            "extra_km": f"{extra_km:.2f}",
            "extra_km_charge": f"{extra_km_charge:.2f}",
            "fuel_charge": f"{fuel_charge:.2f}",
            "late_charge": f"{late_charge:.2f}",
            "damage_charge": f"{damage_charge:.2f}",
            "tolls": f"{tolls_total:.2f}",
            "challans": f"{challans_total:.2f}",
            "loyalty_applied": f"{r.loyalty_applied:.2f}",
            "taxable_total": f"{taxable_total:.2f}",
            "gst_total": f"{gst_total:.2f}",
            "invoice_total": f"{invoice_total:.2f}",
            "deposit": f"{r.deposit_held:.2f}",
            "deposit_refund": f"{deposit_refund:.2f}",
            "balance_due": f"{balance_due:.2f}",
            "loyalty_earned": f"{r.loyalty_earned:.2f}",
        }

    def _handle_book(self, parts: list[str]) -> None:
        _, r_id, ts_s, cust_id, cat_s, pick_s, due_s, addons_s = parts
        cat = VehicleCategory(cat_s.upper())
        pick_ts = datetime.fromisoformat(pick_s)
        due_ts = datetime.fromisoformat(due_s)
        addons = [AddOn(a.strip().upper()) for a in addons_s.split(",") if a.strip()]
        cust = self.customers[cust_id]
        rental = OfficialRental(
            rental_id=r_id,
            booked_ts=datetime.fromisoformat(ts_s),
            customer_id=cust_id,
            category=cat,
            pickup_ts=pick_ts,
            due_ts=due_ts,
            addons=addons,
        )
        try:
            age, _ = rules.validate_driver_eligibility(
                cust.dob, cust.licence_issue_date, pick_ts, cat
            )
            rental.driver_age = age
            dur_charge, _, _ = rules.calculate_duration_billing(cat, pick_ts, due_ts)
            if cust.loyalty_credit > 0:
                redeemed = rules.calculate_loyalty_redeemable(cust.loyalty_credit, dur_charge)
                rental.loyalty_applied = redeemed
                cust.loyalty_credit = rules.money(cust.loyalty_credit - redeemed)
        except ValueError:
            rental.status = "REJECTED"
        self.rentals[r_id] = rental

    def _handle_challan(self, parts: list[str]) -> None:
        _, ch_id, rec_s = parts
        ch = self.challans_master[ch_id]
        ch_rec = ChallanRecord(
            challan_id=ch.challan_id,
            vehicle_id=ch.vehicle_id,
            offence_ts=ch.offence_ts,
            reason=ch.reason,
            amount=ch.amount,
            received_date=date.fromisoformat(rec_s),
        )
        if ch.offence_ts is None:
            return
        for r in self.rentals.values():
            if (
                r.vehicle_id == ch.vehicle_id
                and r.actual_pickup_ts is not None
                and r.return_ts is not None
                and r.actual_pickup_ts <= ch.offence_ts <= r.return_ts
            ):
                r.challans.append(ch_rec)
                break

    def _handle_utilisation(self, parts: list[str]) -> None:
        _, from_s, to_s = parts
        w_start = datetime.combine(date.fromisoformat(from_s), time.min)
        w_end = datetime.combine(date.fromisoformat(to_s), time(23, 59, 59))
        window_hours = ((w_end - w_start).total_seconds() + 1.0) / 3600.0
        for cat in VehicleCategory:
            veh_count = sum(1 for v in self.vehicles.values() if v.category == cat)
            avail_hours = rules.money(veh_count * window_hours)
            rented_hours = 0.0
            cat_rentals = [
                r for r in self.rentals.values()
                if r.category == cat and r.status == "COMPLETED" and r.actual_pickup_ts and r.return_ts
            ]
            rev_pre_tax = 0.0
            for r in cat_rentals:
                if r.actual_pickup_ts and r.return_ts:
                    ov_start = max(w_start, r.actual_pickup_ts)
                    ov_end = min(w_end, r.return_ts)
                    if ov_end > ov_start:
                        rented_hours += (ov_end - ov_start).total_seconds() / 3600.0
                _, summary = self._compute_invoice(r)
                rev_pre_tax += float(summary["taxable_total"])
            util_pct = rules.money((rented_hours / avail_hours) * 100.0) if avail_hours > 0 else 0.0
            self.utilisation_out.append({
                "category": cat.value,
                "vehicles": str(veh_count),
                "available_hours": f"{avail_hours:.2f}",
                "rented_hours": f"{rented_hours:.2f}",
                "utilisation_pct": f"{util_pct:.2f}",
                "rentals": str(len(cat_rentals)),
                "revenue_pre_tax": f"{rev_pre_tax:.2f}",
            })

    def _write_outputs(self, out_dir: Path) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        with (out_dir / "invoice_lines.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["rental_id", "line_no", "line_type", "description", "quantity", "rate", "amount", "gst_rate", "gst_amount"])
            for l in self.invoice_lines_out:
                writer.writerow([
                    l.rental_id, l.line_no, l.line_type, l.description,
                    f"{l.quantity:.2f}", f"{l.rate:.2f}", f"{l.amount:.2f}",
                    f"{l.gst_rate:.2f}", f"{l.gst_amount:.2f}",
                ])

        summary_cols = [
            "rental_id", "status", "duration_blocks", "duration_charge", "addon_charge",
            "extra_km", "extra_km_charge", "fuel_charge", "late_charge", "damage_charge",
            "tolls", "challans", "loyalty_applied", "taxable_total", "gst_total",
            "invoice_total", "deposit", "deposit_refund", "balance_due", "loyalty_earned",
        ]
        with (out_dir / "invoice_summary.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=summary_cols)
            writer.writeheader()
            writer.writerows(self.invoice_summary_out)

        util_cols = [
            "category", "vehicles", "available_hours", "rented_hours",
            "utilisation_pct", "rentals", "revenue_pre_tax",
        ]
        with (out_dir / "utilisation.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=util_cols)
            writer.writeheader()
            writer.writerows(self.utilisation_out)

    def run(self, commands_path: Path, out_dir: Path) -> None:
        for raw_line in commands_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.split("|")]
            cmd = parts[0].upper()

            if cmd == "BOOK":
                self._handle_book(parts)
            elif cmd == "CANCEL":
                _, r_id, ts_s = parts
                r = self.rentals[r_id]
                if r.status == "OPEN":
                    r.status = "CANCELLED"
                    r.cancel_ts = datetime.fromisoformat(ts_s)
            elif cmd == "PICKUP":
                _, r_id, ts_s, v_id, odo_s, fuel_s = parts
                r = self.rentals[r_id]
                r.actual_pickup_ts = datetime.fromisoformat(ts_s)
                r.vehicle_id = v_id
                r.pickup_odometer_km = int(odo_s)
                r.pickup_fuel_eighths = int(fuel_s)
                r.deposit_held = self.categories[r.category.value]["deposit"]
            elif cmd == "EXTEND":
                _, r_id, ts_s, new_due_s = parts
                r = self.rentals[r_id]
                req_ts = datetime.fromisoformat(ts_s)
                new_due = datetime.fromisoformat(new_due_s)
                if rules.can_extend(r.due_ts, req_ts) and new_due > r.due_ts:
                    r.due_ts = new_due
            elif cmd == "RETURN":
                _, r_id, ts_s, odo_s, fuel_s = parts
                r = self.rentals[r_id]
                r.return_ts = datetime.fromisoformat(ts_s)
                r.return_odometer_km = int(odo_s)
                r.return_fuel_eighths = int(fuel_s)
            elif cmd == "DAMAGE":
                _, r_id, grade_s, est_s, flags_s = parts
                r = self.rentals[r_id]
                r.damage_grade = DamageGrade(grade_s.upper())
                r.damage_estimate = float(est_s)
                r.damage_flags = {DamageFlag(f.strip().upper()) for f in flags_s.split(",") if f.strip()}
            elif cmd == "SETTLE":
                _, r_id, _ = parts
                r = self.rentals[r_id]
                if r.status == "OPEN":
                    r.status = "COMPLETED"
                    dur_charge, _, _ = rules.calculate_duration_billing(r.category, r.pickup_ts, r.due_ts)
                    r.loyalty_earned = rules.calculate_loyalty_earned(dur_charge)
                    cust = self.customers[r.customer_id]
                    cust.loyalty_credit = rules.money(cust.loyalty_credit + r.loyalty_earned)
            elif cmd == "CHALLAN":
                self._handle_challan(parts)
            elif cmd == "PRINT_INVOICE":
                _, r_id = parts
                lines, summary = self._compute_invoice(self.rentals[r_id])
                self.invoice_lines_out.extend(lines)
                self.invoice_summary_out.append(summary)
            elif cmd == "PRINT_UTILISATION":
                self._handle_utilisation(parts)

        self._write_outputs(out_dir)
