# Decision Log (Team T082 — PS-044)

1. Kept all business rules (`BR-01`..`BR-11`) in a stateless `rules.py` module so they can be tested independently of booking state.
2. Used an explicit `(weeks, days, hours)` search with `hours <= 8` in `calculate_duration_billing` so edge cases like `6d 23h` pick the cheaper 1-week block.
3. Rounded partial booking durations up to whole hours via `ceil(seconds / 3600)` so any started hour is billed consistently.
4. Calculated km allowance from the billed `(weeks, days, hours)` blocks (`150 km/day`, `6.25 km/hr`) so weekly-billed rentals receive the full 7-day allowance.
5. Computed fuel shortfall as `(pickup_eighths - return_eighths) / 8 * tank_capacity` with no credit for excess fuel.
6. Applied late fees only when `late_seconds > 1800` (30-minute grace), billing started hours after grace up to 4 hours and `daily_rate + 500` beyond 4 hours.
7. Computed driver age and licence age at `pickup_time.date()` using `(month, day)` comparison so drivers turning 25 on pickup day are eligible for `PREMIUM` with no young-driver fee.
8. Modeled `DRUNK_DRIVING` and `UNAUTHORISED_DRIVER` as `DamageFlag` values that void the `Rs.2,000` CDW liability cap.
9. Included traffic challans when `0 <= (received_date - return_date).days <= 30`, adding `Rs.200` processing fee per challan at 0% GST.
10. Separated taxable charges (rental, add-ons, young-driver fee, extra km, fuel, late fees, damage, net of loyalty) at 18% GST from non-taxable items (deposits, tolls, challans) at 0% GST.
11. Credited 2% loyalty only on `COMPLETED`/`CLOSED` rentals and capped redemption at 20% of the next booking's duration charge.
12. Deferred vehicle assignment to `PICKUP` in the batch runner to match `T082-PS-044-sample-data/commands.txt`, while recording `REJECTED` status for ineligible `BOOK` commands.
13. Attributed `fastag_log.csv` tolls and `challans.csv` offences to the rental holding the vehicle at `toll_ts` / `offence_ts`.
14. Ignored `EXTEND` requests made less than 2 hours before `due_ts` so late-return fees apply naturally at `RETURN`.
15. Calculated `utilisation_pct` over the exact `from_date 00:00:00` to `to_date 23:59:59` window (`vehicles * 720h` for 30 days).
