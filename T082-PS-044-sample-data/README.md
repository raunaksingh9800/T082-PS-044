# PS-044 – Car Rental Engine with Fuel Policy, Km Limits and Damage Deposits — Sample Data Pack

Prepared by 10 SECONDS for Team T082.

## Files

| File | What it holds | Row count |
|---|---|---|
| `categories.csv` | 4 vehicle categories with hourly / daily / weekly rates, extra-km rate, km allowance and deposit | 4 data rows |
| `addons.csv` | Add-on prices (child seat, extra driver, CDW, unlimited km) | 4 data rows |
| `vehicles.csv` | 25 vehicles with tank capacity | 25 data rows |
| `customers.csv` | Customers with date of birth, licence issue date and loyalty credit balance | 40 data rows |
| `fastag_log.csv` | FASTag toll deductions on fleet vehicles (pass-through) | 96 data rows |
| `challans.csv` | Traffic challans with the date each was received | 12 data rows |
| `commands.txt` | 60 rentals over 30 days (10 late returns, 8 damage cases, 5 cancellations), challan arrivals and print requests | 307 command lines (excluding comments) |

Row numbers quoted below are 1-based data-row numbers (the header is row 0). Line numbers for `commands.txt` are physical line numbers including comment lines.

## Column reference

Conventions: dates `YYYY-MM-DD`; timestamps `YYYY-MM-DD HH:MM:SS` (24h, IST, no timezone suffix); money in Rs as plain decimals with 2 places (no commas, no symbol); percentages as plain numbers (12.5 means 12.5%); booleans `true`/`false`; IDs uppercase with a fixed prefix. An empty cell means "not applicable" and only appears in columns whose notes say so.

### `categories.csv`

| Column | Type | Units / format | Allowed values | Notes |
|---|---|---|---|---|
| category | enum | — | HATCH, SEDAN, SUV, PREMIUM | primary key |
| hourly_rate | decimal | Rs/hour | — | hourly billing up to 8 hours |
| daily_rate | decimal | Rs/day | — | — |
| weekly_rate | decimal | Rs/week | — | 6 x daily, for 7 or more days |
| extra_km_rate | decimal | Rs/km | — | — |
| km_allowance_per_day | int | km | — | pro-rated by the hour for hourly rentals |
| deposit | decimal | Rs | — | — |

### `addons.csv`

| Column | Type | Units / format | Allowed values | Notes |
|---|---|---|---|---|
| addon | enum | — | CHILD_SEAT, EXTRA_DRIVER, CDW, UNLIMITED_KM | — |
| pricing | enum | — | per_day, pct_of_duration | — |
| value | decimal | Rs per day or % | — | — |

### `vehicles.csv`

| Column | Type | Units / format | Allowed values | Notes |
|---|---|---|---|---|
| vehicle_id | string | VEH-nnn | — | primary key |
| reg_no | string | — | — | — |
| category | string | — | categories.csv | — |
| model | string | — | — | — |
| tank_capacity_l | int | litres | — | fuel shortfall = (8 - eighths) / 8 x tank |
| fuel_type | enum | — | PETROL, DIESEL | — |

### `customers.csv`

| Column | Type | Units / format | Allowed values | Notes |
|---|---|---|---|---|
| customer_id | string | CUS-nnn | — | primary key |
| full_name | string | — | — | — |
| date_of_birth | date | — | — | age on the pickup date |
| licence_issue_date | date | — | — | — |
| mobile | string | 10 digits | — | — |
| loyalty_credit | decimal | Rs | — | opening credit balance |

### `fastag_log.csv`

| Column | Type | Units / format | Allowed values | Notes |
|---|---|---|---|---|
| toll_id | string | TOL-nnnn | — | — |
| vehicle_id | string | — | vehicles.csv | attribute to the rental holding the vehicle at toll_ts |
| toll_ts | timestamp | — | — | — |
| plaza | string | — | — | — |
| amount | decimal | Rs | — | — |

### `challans.csv`

| Column | Type | Units / format | Allowed values | Notes |
|---|---|---|---|---|
| challan_id | string | CHL-nnn | — | — |
| vehicle_id | string | — | vehicles.csv | — |
| offence_ts | timestamp | — | — | attribute to the rental holding the vehicle then |
| offence | string | — | — | — |
| amount | decimal | Rs | — | — |
| received_date | date | — | — | compare with the return date for the 30-day rule |

## Command file format

`commands.txt` holds one command per line in the form `COMMAND_NAME|arg1|arg2|...`. Commands must be processed strictly in file order. Lines starting with `#` are comments and blank lines are ignored. An empty argument (two adjacent `|`) means "not supplied". Every command used in this pack:

| Command | Arguments (in order) | Meaning |
|---|---|---|
| `BOOK` | `rental_id|ts|customer_id|category|pickup_ts|due_ts|addons` | Quote and book (eligibility checks; deposit held at pickup) |
| `CANCEL` | `rental_id|ts` | Customer cancellation before pickup |
| `PICKUP` | `rental_id|ts|vehicle_id|odometer_km|fuel_eighths` | Vehicle handed over |
| `EXTEND` | `rental_id|ts|new_due_ts` | Extension request |
| `RETURN` | `rental_id|ts|odometer_km|fuel_eighths` | Vehicle returned |
| `DAMAGE` | `rental_id|grade|estimate|flags` | Damage report at return; grade MINOR / MODERATE / MAJOR; flags empty, DRUNK_DRIVING or UNAUTHORISED_DRIVER |
| `SETTLE` | `rental_id|ts` | Close the rental: invoice and deposit settlement |
| `CHALLAN` | `challan_id|received_date` | A challan from challans.csv arrives |
| `PRINT_INVOICE` | `rental_id` | Print the rental invoice |
| `PRINT_UTILISATION` | `from_date|to_date` | Print fleet utilisation per category |

## Planted scenarios

Every edge case in the brief, mapped to the exact record where it occurs, followed by extra traps.

- **EC-01 Rental of exactly 8 hours (hourly vs daily break-even)**
  - HATCH booked 09:00–17:00 = exactly 8 hours: 8 x Rs 120 = 960 vs daily 1800 -> cheapest combination; km allowance pro-rated 150 x 8/24 = 50 km, 95 km driven — commands.txt line 6 (`BOOK|RNT-006|2026-09-24 09:15:00|CUS-027|HATCH|2026-10-03 09:00:00|2026-10-03 17:00:00|`); commands.txt line 40 (`PICKUP|RNT-006|2026-10-03 09:00:00|VEH-002|16395|8`); commands.txt line 47 (`RETURN|RNT-006|2026-10-03 16:50:00|16490|8`)
- **EC-02 Rental of 6 days 23 hours (weekly cheaper than daily x 7?)**
  - SEDAN 2026-10-05 10:00 -> 2026-10-12 09:00 = 6 days 23 hours: 6 days + 23 hours of hourly vs 7 dailies vs the weekly block (valid only for 7+ days?) — commands.txt line 8 (`BOOK|RNT-009|2026-09-26 15:30:00|CUS-031|SEDAN|2026-10-05 10:00:00|2026-10-12 09:00:00|CHILD_SEAT`); commands.txt line 54 (`PICKUP|RNT-009|2026-10-05 10:00:00|VEH-011|29008|8`); commands.txt line 124 (`RETURN|RNT-009|2026-10-12 08:40:00|29988|8`)
- **EC-03 Return at exactly 30 minutes past due**
  - Return at due + 30 min 00 s (inside the grace?) and at due + 31 min (one started hour charged) — commands.txt line 51 (`BOOK|RNT-011|2026-10-04 12:45:00|CUS-020|HATCH|2026-10-06 08:00:00|2026-10-07 08:00:00|`); commands.txt line 61 (`PICKUP|RNT-011|2026-10-06 08:00:00|VEH-001|12655|8`); commands.txt line 72 (`RETURN|RNT-011|2026-10-07 08:30:00|12865|8`); commands.txt line 59 (`BOOK|RNT-019|2026-10-05 17:15:00|CUS-025|HATCH|2026-10-08 08:00:00|2026-10-09 08:00:00|`); commands.txt line 88 (`PICKUP|RNT-019|2026-10-08 08:00:00|VEH-001|47398|8`); commands.txt line 92 (`RETURN|RNT-019|2026-10-09 08:31:00|47578|8`)
- **EC-04 Driver turning 25 on the pickup date**
  - Customer born 2001-10-10 turns 25 on the pickup date 2026-10-10 -> young-driver fee (under 25) applies or not? — customers.csv row 10 (CUS-010); commands.txt line 79 (`BOOK|RNT-022|2026-10-07 14:15:00|CUS-010|SUV|2026-10-10 10:00:00|2026-10-12 10:00:00|`); commands.txt line 102 (`PICKUP|RNT-022|2026-10-10 10:00:00|VEH-019|55978|8`); commands.txt line 126 (`RETURN|RNT-022|2026-10-12 09:30:00|56398|8`)
- **EC-05 Fuel returned at 7/8 on a 40-litre tank**
  - SEDAN with a 40-litre tank picked up at 8/8, returned at 7/8 -> 5 litres short x Rs 110 + Rs 300 refuelling fee — commands.txt line 75 (`BOOK|RNT-032|2026-10-07 09:30:00|CUS-029|SEDAN|2026-10-14 09:00:00|2026-10-15 09:00:00|`); commands.txt line 147 (`PICKUP|RNT-032|2026-10-14 09:00:00|VEH-011|45651|8`); commands.txt line 160 (`RETURN|RNT-032|2026-10-15 08:45:00|45811|7`)
- **EC-06 Damage of Rs 2,000 exactly with waiver**
  - MODERATE damage estimate exactly Rs 2,000 on a rental with CDW (liability cap Rs 2,000 per incident) — commands.txt line 151 (`BOOK|RNT-037|2026-10-14 13:30:00|CUS-040|HATCH|2026-10-16 10:00:00|2026-10-18 10:00:00|CDW`); commands.txt line 169 (`PICKUP|RNT-037|2026-10-16 10:00:00|VEH-003|26764|8`); commands.txt line 190 (`RETURN|RNT-037|2026-10-18 09:10:00|27064|8`); commands.txt line 191 (`DAMAGE|RNT-037|MODERATE|2000.00|`)
- **EC-07 Challan received on day 30 after return**
  - Two challans for the same rental (returned 2026-10-03): one received 2026-11-02 = day 30 after return, one received 2026-11-03 = day 31 — commands.txt line 4 (`BOOK|RNT-002|2026-09-23 19:45:00|CUS-013|SUV|2026-10-01 09:00:00|2026-10-03 09:00:00|`); commands.txt line 24 (`PICKUP|RNT-002|2026-10-01 09:00:00|VEH-018|42470|8`); commands.txt line 38 (`RETURN|RNT-002|2026-10-03 08:20:00|42990|8`); challans.csv row 4 (CHL-004); challans.csv row 5 (CHL-005); commands.txt line 278 (`CHALLAN|CHL-004|2026-11-02`); commands.txt line 280 (`CHALLAN|CHL-005|2026-11-03`)
- **EC-08 Charges exceeding deposit with a loyalty credit applied**
  - Customer with Rs 540.00 loyalty credit (capped at 20% of the rental charge); late return 6 h 30 min (> 4 h: full day + Rs 500), 340 extra km, fuel 3/8 short and Rs 6,500 damage -> charges exceed the Rs 3,000 deposit, balance invoiced — customers.csv row 36 (CUS-036); commands.txt line 129 (`BOOK|RNT-044|2026-10-12 11:00:00|CUS-036|HATCH|2026-10-20 09:00:00|2026-10-22 09:00:00|`); commands.txt line 206 (`PICKUP|RNT-044|2026-10-20 09:00:00|VEH-001|46058|8`); commands.txt line 225 (`RETURN|RNT-044|2026-10-22 15:30:00|46698|5`); commands.txt line 226 (`DAMAGE|RNT-044|MODERATE|6500.00|`)
- **Extra traps (not in the brief, but realistic):**
  - MAJOR damage Rs 48,000 with CDW but the report flags DRUNK_DRIVING -> waiver void, full liability — commands.txt line 165 (`BOOK|RNT-043|2026-10-15 19:15:00|CUS-009|SUV|2026-10-19 11:00:00|2026-10-21 11:00:00|CDW`); commands.txt line 200 (`PICKUP|RNT-043|2026-10-19 11:00:00|VEH-017|45528|8`); commands.txt line 212 (`RETURN|RNT-043|2026-10-21 10:00:00|45908|8`); commands.txt line 213 (`DAMAGE|RNT-043|MAJOR|48000.00|DRUNK_DRIVING`)
  - 23-year-old customer tries to book PREMIUM -> rejected (under 25 cannot book PREMIUM) — customers.csv row 15 (CUS-015); commands.txt line 80 (`BOOK|RNT-026|2026-10-07 15:30:00|CUS-015|PREMIUM|2026-10-11 10:00:00|2026-10-12 10:00:00|`)
  - Licence issued 11 months before pickup -> ineligible (licence must be at least 1 year old) — customers.csv row 23 (CUS-023); commands.txt line 119 (`BOOK|RNT-030|2026-10-11 20:45:00|CUS-023|HATCH|2026-10-13 09:00:00|2026-10-13 18:00:00|`)
  - Extension requested exactly 2 h before due (billed at normal rates) vs 1 h 30 min before due (treated as a late return) — commands.txt line 163 (`BOOK|RNT-052|2026-10-15 15:45:00|CUS-001|SEDAN|2026-10-24 09:00:00|2026-10-26 09:00:00|`); commands.txt line 241 (`PICKUP|RNT-052|2026-10-24 09:00:00|VEH-010|25786|8`); commands.txt line 252 (`EXTEND|RNT-052|2026-10-26 07:00:00|2026-10-26 11:00:00`); commands.txt line 254 (`RETURN|RNT-052|2026-10-26 11:00:00|26046|8`); commands.txt line 204 (`BOOK|RNT-053|2026-10-19 19:15:00|CUS-020|SEDAN|2026-10-24 10:00:00|2026-10-26 10:00:00|`); commands.txt line 242 (`PICKUP|RNT-053|2026-10-24 10:00:00|VEH-011|15406|8`); commands.txt line 253 (`EXTEND|RNT-053|2026-10-26 08:30:00|2026-10-26 13:00:00`); commands.txt line 256 (`RETURN|RNT-053|2026-10-26 13:00:00|15656|8`)
  - UNLIMITED_KM add-on (20% of the duration charge) on a 700 km trip -> no extra-km charge — commands.txt line 223 (`BOOK|RNT-055|2026-10-22 10:30:00|CUS-025|HATCH|2026-10-25 10:00:00|2026-10-27 10:00:00|UNLIMITED_KM`); commands.txt line 245 (`PICKUP|RNT-055|2026-10-25 10:00:00|VEH-001|62680|8`); commands.txt line 260 (`RETURN|RNT-055|2026-10-27 09:00:00|63380|8`)
  - Cancellations 30 h, exactly 24 h, exactly 6 h and 5 h before pickup -> 100% / boundary / boundary / 0% refund; deposit always returned — commands.txt line 259 (`CANCEL|RNT-057|2026-10-27 04:00:00`); commands.txt line 262 (`CANCEL|RNT-058|2026-10-27 10:00:00`); commands.txt line 264 (`CANCEL|RNT-059|2026-10-28 04:00:00`); commands.txt line 265 (`CANCEL|RNT-060|2026-10-28 05:00:00`)

## What is NOT in this pack

Expected outputs are not provided for this set. Validate your engine with your own test suite against the rules in your brief (BR-01 … BR-nn). A separate hidden input set with the same schema will be used at final evaluation; outputs are compared field-for-field, so follow the column formats above exactly in your own output.

## Output format expected at evaluation

Produce these CSV files (header row, same conventions as above, rows sorted as stated). Where the brief is silent on a format detail the choice below is binding for evaluation.

### `invoice_lines.csv`

One row per invoice line per PRINT_INVOICE.

Columns, in order: `rental_id`, `line_no`, `line_type`, `description`, `quantity`, `rate`, `amount`, `gst_rate`, `gst_amount`

### `invoice_summary.csv`

One row per PRINT_INVOICE.

Columns, in order: `rental_id`, `status`, `duration_blocks`, `duration_charge`, `addon_charge`, `extra_km`, `extra_km_charge`, `fuel_charge`, `late_charge`, `damage_charge`, `tolls`, `challans`, `loyalty_applied`, `taxable_total`, `gst_total`, `invoice_total`, `deposit`, `deposit_refund`, `balance_due`, `loyalty_earned`

### `utilisation.csv`

One row per category per PRINT_UTILISATION.

Columns, in order: `category`, `vehicles`, `available_hours`, `rented_hours`, `utilisation_pct`, `rentals`, `revenue_pre_tax`

Binding choices: `duration_blocks` describes the chosen combination as e.g. `1W+0D+3H`; `status` is COMPLETED, CANCELLED, REJECTED or OPEN; `line_type` is DURATION, ADDON, YOUNG_DRIVER, EXTRA_KM, FUEL, REFUEL_FEE, LATE, LATE_PENALTY, DAMAGE, TOLL, CHALLAN, CHALLAN_FEE, LOYALTY or CANCELLATION; utilisation_pct has 2 decimals over 2026-10-01 00:00 – 2026-10-30 23:59.
