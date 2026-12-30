"""Integration tests for full lifecycle, utilisation report, and CLI runner."""

from datetime import date, datetime
from pathlib import Path

from rental_engine.cli import load_masters, run_commands
from rental_engine.engine import RentalEngine
from rental_engine.models import (
    AddOn,
    Customer,
    DamageGrade,
    DamageReport,
    RentalStatus,
    Vehicle,
    VehicleCategory,
)


def test_full_lifecycle_with_extension_and_utilisation():
    engine = RentalEngine()
    engine.add_vehicle(Vehicle("V1", "KA01AB1001", VehicleCategory.HATCH, "Swift", 40.0, 1000, 8))
    engine.add_customer(Customer("C1", "Aarav", date(1995, 5, 10), date(2016, 7, 1)))

    b = engine.book(
        "B100",
        "C1",
        VehicleCategory.HATCH,
        datetime(2026, 12, 1, 9, 0),
        datetime(2026, 12, 2, 9, 0),
        addons=[AddOn.CHILD_SEAT],
    )
    assert b.status == RentalStatus.BOOKED
    engine.hold_deposit("B100")
    engine.pickup("B100", 1000, 8)
    # Extend 4 hours before due time
    engine.extend("B100", datetime(2026, 12, 2, 5, 0), datetime(2026, 12, 3, 9, 0))
    assert b.duration_charge == 3600.0

    engine.return_vehicle("B100", datetime(2026, 12, 3, 9, 0), 1250, 8, DamageReport(DamageGrade.NONE))
    inv = engine.close_rental("B100")
    assert inv.status == RentalStatus.CLOSED
    assert inv.loyalty_earned == 72.0  # 2% of 3600

    report = engine.fleet_utilisation_report()
    hatch = next(r for r in report if r.category == VehicleCategory.HATCH)
    assert hatch.completed_bookings == 1
    assert hatch.total_booked_hours == 48.0
    assert hatch.total_revenue == inv.total_invoice


def test_sample_data_cli_end_to_end():
    root = Path(__file__).resolve().parent.parent
    data_dir = root / "sample_data"
    engine = RentalEngine()
    load_masters(engine, data_dir)
    outputs = run_commands(engine, data_dir / "commands.txt")
    joined = "\n".join(outputs)
    assert "[ERROR" not in joined
    assert "INVOICE B001 (CLOSED)" in joined
    assert "INVOICE B005 (CANCELLED)" in joined
    assert "INVOICE B006 (NO_SHOW)" in joined
    assert "FLEET UTILISATION REPORT" in joined


def test_official_t082_data_pack_end_to_end(tmp_path):
    from rental_engine.official_runner import OfficialDataPackRunner

    root = Path(__file__).resolve().parent.parent
    pack_dir = root / "T082-PS-044-sample-data"
    if not pack_dir.exists():
        return

    runner = OfficialDataPackRunner(pack_dir)
    runner.run(pack_dir / "commands.txt", tmp_path)

    assert len(runner.rentals) == 60
    assert (tmp_path / "invoice_lines.csv").exists()
    assert (tmp_path / "invoice_summary.csv").exists()
    assert (tmp_path / "utilisation.csv").exists()

    by_id = {row["rental_id"]: row for row in runner.invoice_summary_out}
    assert by_id["RNT-006"]["duration_blocks"] == "0W+0D+8H"
    assert by_id["RNT-006"]["extra_km"] == "45.00"
    assert by_id["RNT-009"]["duration_blocks"] == "1W+0D+0H"
    assert by_id["RNT-011"]["late_charge"] == "0.00"
    assert float(by_id["RNT-019"]["late_charge"]) > 0.0
    assert by_id["RNT-002"]["challans"] == "1200.00"
    assert by_id["RNT-026"]["status"] == "REJECTED"
    assert by_id["RNT-030"]["status"] == "REJECTED"
    assert by_id["RNT-037"]["damage_charge"] == "2000.00"
    assert by_id["RNT-043"]["damage_charge"] == "48000.00"
    assert float(by_id["RNT-044"]["balance_due"]) > 0.0

