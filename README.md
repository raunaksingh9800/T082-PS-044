# PS-044: Car Rental Engine

Team T082 (CSD) — R L Shashank (1AT24CG063), Raunak Singh (1AT24CG064)

Command-file driven self-drive car rental engine implementing duration tariffs, km limits, full-to-full fuel billing, late fees, driver eligibility, damage waivers, FASTag tolls, challan processing, 18% GST, loyalty credits, deposit settlement, and fleet utilisation reporting.

## Setup & Requirements

- Python 3.10+ (tested on Python 3.12)
- `pytest` (for running the test suite)

## Running the Engine

Run against the Team T082 sample data pack (`T082-PS-044-sample-data/`):

```bash
python3 -m rental_engine.cli --data-dir T082-PS-044-sample-data --commands T082-PS-044-sample-data/commands.txt --out-dir output
```

Generated evaluation CSVs in `output/`:
- `invoice_lines.csv`
- `invoice_summary.csv`
- `utilisation.csv`

## Running Tests

```bash
pytest
```

## Documentation

- `docs/Design_Document.pdf` — Domain glossary, class diagram, booking state diagram, and business-rule register (`BR-01`–`BR-11`).
- `docs/DECISION_LOG.md` — Summary of design decisions.
