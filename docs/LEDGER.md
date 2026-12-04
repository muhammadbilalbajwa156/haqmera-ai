# HaqDiary wage ledger

HaqDiary reconciles confirmed records against the agreement for one job. The ledger, analytics, monitoring, greeting and PDF calculations run in Python with zero model calls. Amounts are Decimal PKR. Calendar dates follow Asia/Karachi. Reporting windows include both endpoints, and cash received after the supplied Pakistan as-of date is excluded. The ledger's `computed_at` is that date's Pakistan midnight expressed in UTC.

## Attendance and expected pay

A Phase 1 wage entry establishes attendance and reports pay for its work date. Diary work and overtime records also establish attendance. A holiday or absence contributes zero expected pay unless the same date has an affirmative work record. Payments and notes alone leave attendance unknown. A period with money recorded and no verified work reports its cash and other recorded amounts, sets `missing_inputs` to include `attendance` and leaves the balance and overpayment amounts unset.

`WORK_DAY.hours_worked` means total hours for the day, including overtime. The ledger takes the highest total-hours snapshot for the date. Separate overtime entries can record multiple portions of the day. An overtime total on the work-day snapshot and the total from separate entries are alternative observations of the same hours, so the larger one is used. The hourly calculation subtracts explicit overtime from total hours before applying the regular hourly rate. The ledger uses total hours at the base rate when no overtime hours are supplied. An overtime amount greater than the recorded total makes the calculation incomplete. A new work-day submission with both values must satisfy the same relationship. Older records remain readable.

Terms apply from `effective_from` through the day before `effective_to`. Each recorded day uses its effective terms version.

| Arrangement | Expected regular pay on a recorded workday |
| --- | --- |
| Daily | Agreed daily rate |
| Hourly | Agreed hourly rate × regular hours |
| Weekly | Agreed weekly rate ÷ agreed working days per week |
| Monthly | Agreed monthly rate ÷ agreed working days per month |
| Piece rate | Incomplete until earnings can be calculated from recorded units and terms |

Weekly cycles begin on Monday, and monthly cycles begin on the first calendar day. For each terms version and cycle, allocate the agreed rate in paisa over the agreed number of workdays. Give one extra paisa to each of the earliest recorded workdays until the remainder is exhausted. Use the same cycle and employment attendance when slicing reports. For example, PKR 100 across three recorded workdays is PKR 33.34, 33.33 and 33.33. The calculation needs attendance from the start of the pay cycle, even when the displayed report starts later.

Overtime adds `overtime hours × hourly basis × contractual multiplier`. For hourly work the agreed hourly rate is the basis. Other arrangements divide the unrounded regular daily amount by agreed standard hours per day. The multiplier must come from the worker's agreement. Daily and hourly arrangements round the combined day amount to two decimal places using Decimal `ROUND_HALF_UP`. Weekly and monthly arrangements add rounded overtime to the allocated regular amount so the regular total preserves the agreed rate.

Missing terms, hours, or divisors on a recorded workday leave the expected total and balance unset. The response keeps known attendance and recorded money. Each recorded day has its contributing IDs and structured calculation operands. PDFs use those operands and localized guidance in Urdu, Roman Urdu, Shahmukhi Punjabi, and English.

## Payment identity and allocation

- A canonical receipt is scoped to the worker and job. It matches a Phase 1 wage entry and a diary `PAYMENT` only when their payment date and actual cash amount match and the diary row links to the wage entry with `linked_wage_entry_id` or shares its source idempotency key. Phase 1 uses the work date as the receipt date. Readers check both sources on matching cash dates outside the requested earned period. The calculation counts the receipt once and keeps both sources. Explicit diary coverage determines allocation when supplied. Conflicting coverage for the same linked receipt is held for review across all affected windows.
- Equal-valued receipts from different workers, jobs, or payment dates are independent. A same-job, same-date, same-amount cross-source match with no verified link produces a `possible_duplicate` finding with both IDs. The ledger holds the uncertain diary receipt out of the total and leaves the payable balance unset pending review. The worker can link the diary row to the matching wage or mark it `separate_receipt: true` to confirm an independent receipt. The original records and their revision history are preserved.
- A diary wage payment is credited to its work date or, when no work date is supplied, its receipt date. The cash date is `payment_date`, then `work_date`, then the Pakistan creation date.
- Salary, partial pay, and bonuses with explicit coverage are allocated across the inclusive covered calendar dates. Any extra paisa go to the earliest dates in that coverage. A narrow report takes its shares from the original split. Payments with no coverage stay in full on the receipt date and emit a `payment_coverage` finding so the worker can identify their earned dates. Their cash location stays the same across report windows.
- All payment amounts describe the cash actually received by default. When the recorded `amount_pkr` is gross pay, the worker supplies `cash_received_pkr` for the actual cash, from zero through the stated gross amount. The ledger uses the cash value once. A separate `DEDUCTION` records the amount withheld and leaves recorded cash unchanged. `deduction_authorized: true` allows that deduction to settle up to the remaining obligation on its work date. An explanation alone records the stated reason and leaves authorization unknown. An unexplained, unauthorized deduction can trigger a review. The breakdown omits reasons and notes.
- An advance uses `payment_date` for the cash received and `work_date`, when present, for the obligation it offsets. The linked amount applies up to the remaining gap on that day. The cash and offset can appear in separate reports. An advance without a work-date link can offset the balance of the reporting period that contains its cash date. Advances cannot cause an overpayment.
- Soft-deleted records are excluded. Additive input fields default to absent so older documents and equivalent retries retain their meaning.

```text
received = reconciled wage + salary + partial pay + bonus cash
balance before credits = max(expected − received, 0)
authorized deductions applied = min(eligible authorized deductions, balance before credits)
advances applied = min(eligible advances, balance after authorized deductions)
outstanding = max(expected − received − authorized deductions applied − advances applied, 0)
overpaid = max(received − expected, 0)
```

Phase 1 summaries compare confirmed receipts once per job and work date. They retain the original receipt count. The greeting uses job-day grouping for legacy pay comparisons and reconciled ledger amounts for jobs with confirmed terms. Greeting facts attach the IDs behind each figure. Callers scope unassigned Phase 1 records to the relevant primary job before computing a Phase 3 ledger.

## Analytics and monitoring

Daily, Monday-based weekly, and calendar-month series group the same day lines. Each point reports allocated cash and recorded attendance. Cash without verified work leaves that bucket's balance unset. Linked advance credits stay on their obligation date. Unlinked advances are available in the bucket containing their receipt date, so outstanding across a report can differ from the sum of individual bucket balances.

A contractual shortfall is a discrepancy against agreed pay in the worker's records. A record gap flags information that is missing from the diary. Repeated partial payments and unexplained deductions are informational signals. Pay calculations and alerts make no finding under labour law.

| Alert | When it applies |
| --- | --- |
| Underpayment | Computable pay for a recorded day exceeds eligible payments after authorized deductions and advance offsets. Weekly and monthly day comparisons require a date-linked wage. A closed pay cycle past its agreed payday and grace also gets a period comparison when terms and recorded attendance support it and the available payments only partly settle it. |
| Consecutive underpayment | Three or more recorded workdays in a row have shortfalls. Days without recorded work do not interrupt a streak. A fully paid or uncomputable recorded workday interrupts it. |
| Missing salary | A weekly or monthly payday plus grace has passed, there is recorded work in the pay period, and no eligible wage, salary or partial payment has been recorded for it. Paydays beyond a month's length fall on its last day. |
| Repeated partial | At least two reconciled partial payments belong to the same pay period. The coverage start, when present, anchors the period. Other jobs use calendar months. |
| Unexplained deduction | A deduction has neither authorization nor a stated reason. |
| Overtime discrepancy | A day-specific shortfall includes contractual overtime. The amount is capped at the overtime pay. |
| Outstanding carried | The previous calendar month has a positive computable outstanding balance. |
| Missing records | At least three expected workdays in the seven completed Pakistan dates before today have no diary record. A payday past grace also flags a record gap when there is insufficient attendance to check the pay period. Weekly holidays from the agreement are excluded. |

For specific-day comparisons, an unlinked advance is applied once in the date order of eligible shortfalls. A linked advance applies only to its work date. Matching payments under review suspend disputed balance calculations.

Monitoring covers the previous calendar month and the current month through today. It upserts findings by stable job and period keys, resolves findings it can reevaluate, expires rolling gaps and carry alerts as their windows move, and writes an audit event with measured duration and zero model calls. Historical findings outside the review window retain their state.

A consecutive-underpayment alert keeps its ID as the streak grows. Its ID uses the first recorded day in the streak. Monitoring creates at most one notification for each alert ID.

## Worked examples

- **Split daily wage.** Two receipts of PKR 700 and PKR 500 settle one PKR 1,200 workday.
- **Terms change.** PKR 1,200 applied on the last day of the earlier agreement and PKR 1,400 on the first day of the new terms produce PKR 2,600 expected. PKR 2,400 received leaves PKR 200 outstanding.
- **Hourly work with overtime.** At PKR 100 an hour, ten total hours include two overtime hours at 1.5×. The eight regular hours earn PKR 800 and the overtime earns PKR 300, for PKR 1,100 total.
- **Withheld deduction.** PKR 1,100 received against PKR 1,200 agreed leaves PKR 100 outstanding. Recording the PKR 100 withholding on the payslip leaves received cash at PKR 1,100. Explicitly authorizing that deduction settles the PKR 100.
- **Linked advance.** A PKR 300 advance received October 31 and linked to a PKR 1,000 workday on November 1 leaves PKR 700 outstanding on November 1.

## Verification

Run the checked-in golden cases with the deterministic evaluator. It writes JSON and Markdown reports and exits with a nonzero status on any mismatch.

```sh
PYTHONPATH=backend uv run python -m evaluations.phase3.run_ledger_eval
uv run pytest backend/tests_p3/ledger backend/tests_p3/monitoring backend/tests_p3/reports
```
