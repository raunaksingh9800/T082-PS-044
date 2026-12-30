"""Command-file driven CLI runner for PS-044 Car Rental Engine."""

from __future__ import annotations

import argparse
import csv
from datetime import date, datetime
from pathlib import Path

from rental_engine.engine import RentalEngine
from rental_engine.models import (
    AddOn,
    ChallanRecord,
    Customer,
    DamageFlag,
    DamageGrade,
    DamageReport,
    TollRecord,
    Vehicle,
    VehicleCategory,
)


def _parse_addons(raw: str) -> set[AddOn]:
    if not raw or raw.strip().upper() == "NONE":
        return set()
    return {AddOn(item.strip().upper()) for item in raw.split(",") if item.strip()}


def _parse_flags(raw: str) -> set[DamageFlag]:
    if not raw or raw.strip().upper() == "NONE":
        return set()
    return {DamageFlag(item.strip().upper()) for item in raw.split(",") if item.strip()}


def load_masters(engine: RentalEngine, data_dir: Path) -> None:
    """Load vehicles.csv and customers.csv into the engine."""
    vehicles_path = data_dir / "vehicles.csv"
    with vehicles_path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            engine.add_vehicle(
                Vehicle(
                    vehicle_id=row["vehicle_id"].strip(),
                    registration_no=row["registration_no"].strip(),
                    category=VehicleCategory(row["category"].strip().upper()),
                    model_name=row["model_name"].strip(),
                    tank_capacity_litres=float(row["tank_capacity_litres"]),
                    odometer_km=int(row["odometer_km"]),
                    fuel_eighths=int(row["fuel_eighths"]),
                )
            )

    customers_path = data_dir / "customers.csv"
    with customers_path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            engine.add_customer(
                Customer(
                    customer_id=row["customer_id"].strip(),
                    name=row["name"].strip(),
                    dob=date.fromisoformat(row["dob"].strip()),
                    licence_issue_date=date.fromisoformat(row["licence_issue_date"].strip()),
                    loyalty_credit=float(row.get("loyalty_credit", 0.0)),
                )
            )


def run_commands(engine: RentalEngine, commands_path: Path) -> list[str]:
    """Execute pipe-delimited commands from commands_path and return output lines."""
    outputs: list[str] = []
    for line_no, raw_line in enumerate(commands_path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        cmd = parts[0].upper()

        try:
            if cmd == "QUOTE":
                _, cust_id, cat, pickup_s, due_s, addons_s, loyalty_s = parts
                q = engine.quote(
                    customer_id=cust_id,
                    category=VehicleCategory(cat.upper()),
                    pickup_time=datetime.fromisoformat(pickup_s),
                    due_time=datetime.fromisoformat(due_s),
                    addons=_parse_addons(addons_s),
                    use_loyalty=loyalty_s.lower() == "true",
                )
                outputs.append(
                    f"[QUOTE] {cust_id} {q['category']} ({q['duration_breakdown']}): "
                    f"Total=INR {q['total_quote']:,.2f}, Deposit=INR {q['deposit_required']:,.2f}"
                )
            elif cmd == "BOOK":
                _, b_id, cust_id, cat, pickup_s, due_s, addons_s, loyalty_s = parts
                b = engine.book(
                    booking_id=b_id,
                    customer_id=cust_id,
                    category=VehicleCategory(cat.upper()),
                    pickup_time=datetime.fromisoformat(pickup_s),
                    due_time=datetime.fromisoformat(due_s),
                    addons=_parse_addons(addons_s),
                    use_loyalty=loyalty_s.lower() == "true",
                )
                outputs.append(
                    f"[BOOKED] {b.booking_id} vehicle={b.vehicle_id} prepaid=INR {b.prepaid_amount:,.2f}"
                )
            elif cmd == "HOLD_DEPOSIT":
                _, b_id = parts
                b = engine.hold_deposit(b_id)
                outputs.append(f"[DEPOSIT_HELD] {b.booking_id} INR {b.deposit_held:,.2f}")
            elif cmd == "PICKUP":
                _, b_id, odo_s, fuel_s = parts
                b = engine.pickup(b_id, int(odo_s), int(fuel_s))
                outputs.append(
                    f"[PICKUP] {b.booking_id} odo={b.pickup_odometer_km} fuel={b.pickup_fuel_eighths}/8"
                )
            elif cmd == "EXTEND":
                _, b_id, req_s, new_due_s = parts
                b = engine.extend(
                    b_id,
                    datetime.fromisoformat(req_s),
                    datetime.fromisoformat(new_due_s),
                )
                outputs.append(
                    f"[EXTENDED] {b.booking_id} new_due={b.due_time.isoformat()} "
                    f"duration_charge=INR {b.duration_charge:,.2f}"
                )
            elif cmd == "ADD_TOLL":
                _, b_id, toll_id, amt_s, ts_s, plaza = parts
                engine.add_toll(
                    b_id,
                    TollRecord(
                        toll_id=toll_id,
                        amount=float(amt_s),
                        timestamp=datetime.fromisoformat(ts_s),
                        plaza=plaza,
                    ),
                )
            elif cmd == "ADD_CHALLAN":
                _, b_id, ch_id, amt_s, rec_s, reason = parts
                engine.add_challan(
                    b_id,
                    ChallanRecord(
                        challan_id=ch_id,
                        amount=float(amt_s),
                        received_date=date.fromisoformat(rec_s),
                        reason=reason,
                    ),
                )
            elif cmd == "RETURN":
                _, b_id, ret_s, odo_s, fuel_s, grade_s, est_s, flags_s = parts
                report = DamageReport(
                    grade=DamageGrade(grade_s.upper()),
                    estimated_cost=float(est_s),
                    flags=_parse_flags(flags_s),
                )
                b = engine.return_vehicle(
                    b_id,
                    datetime.fromisoformat(ret_s),
                    int(odo_s),
                    int(fuel_s),
                    report,
                )
                outputs.append(
                    f"[RETURNED] {b.booking_id} odo={b.return_odometer_km} fuel={b.return_fuel_eighths}/8"
                )
            elif cmd == "CLOSE":
                _, b_id = parts
                inv = engine.close_rental(b_id)
                outputs.append(engine.format_invoice(inv))
            elif cmd == "CANCEL":
                _, b_id, cancel_s = parts
                inv = engine.cancel(b_id, datetime.fromisoformat(cancel_s))
                outputs.append(engine.format_invoice(inv))
            elif cmd == "NO_SHOW":
                _, b_id = parts
                inv = engine.mark_no_show(b_id)
                outputs.append(engine.format_invoice(inv))
            elif cmd == "UTILISATION_REPORT":
                outputs.append(engine.format_utilisation_report())
            else:
                outputs.append(f"[ERROR line {line_no}] Unknown command: {cmd}")
        except Exception as exc:
            outputs.append(f"[ERROR line {line_no} ({cmd})] {exc}")

    return outputs


def main() -> None:
    parser = argparse.ArgumentParser(description="PS-044 Car Rental Engine CLI (Team T082)")
    parser.add_argument("--data-dir", type=Path, default=Path("T082-PS-044-sample-data"), help="Directory with CSV masters")
    parser.add_argument("--commands", type=Path, default=None, help="Path to commands.txt")
    parser.add_argument("--out-dir", type=Path, default=Path("output"), help="Output directory for CSVs (official format)")
    args = parser.parse_args()

    commands_path = args.commands or (args.data_dir / "commands.txt")
    if (args.data_dir / "categories.csv").exists():
        from rental_engine.official_runner import OfficialDataPackRunner

        runner = OfficialDataPackRunner(args.data_dir)
        runner.run(commands_path, args.out_dir)
        print(f"Processed {len(runner.rentals)} rentals. Wrote CSVs to {args.out_dir}/")
        return

    engine = RentalEngine()
    load_masters(engine, args.data_dir)
    results = run_commands(engine, commands_path)
    print("\n\n".join(results))


if __name__ == "__main__":
    main()
