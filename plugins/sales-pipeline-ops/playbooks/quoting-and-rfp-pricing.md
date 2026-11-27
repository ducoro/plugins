# Zero-Fabrication Quoting, RFP Go/No-Go & Win/Loss Playbook

Proposals and quotes are binding commercial commitments—a fabricated unit rate, missing exclusion, or quietly softened deposit costs real margin.

## 1. Anchor Pricing on Real Comparables (Never Invent Numbers)

Always derive pricing from what the business has actually charged (`win-loss.jsonl` won/lost comparables, `sales-config.json` rate card, past proposals, or principal-supplied figures):
- **Never invent**: labor rates, material costs, subcontractor quotes, lead times, discounts, or dimensions estimated from an unscaled photo.
- **Honest blank over plausible guess**: When any line item lacks a verified unit rate or quantity, leave `unitPrice: null` (or `"MISSING_RATE"`) so `scripts/quote_pricing_engine.py` explicitly blocks client export with `missing_unit_rate` and hands the principal a 5-second fill-in list.
- **Rate-card & comparable variance**: If a quoted unit rate deviates by `> 15%` from `rateCard`, flag `rate_variance_exceeded`; if total deviates `> 25%` from same-currency historical won comparables in `win-loss.jsonl`, flag `comparable_price_variance` and explain the scope delta.
- **Line structure & options**: Group lines into customer-intelligible decisions (so buyers can trim scope rather than reject a lump sum). When presenting options, offer 2–3 tiers max with one clearly labeled recommended option—never offer a lowball option the business cannot deliver cleanly.
- **Tax & currency clarity**: Support both tax-exclusive (`taxInclusive: false`, tax added on top) and tax-inclusive (`taxInclusive: true`, tax backed out transparently for VAT/fapiao scenarios) using exact `Decimal` arithmetic.

## 2. Explicit Scope Protection & Internal Risk Separation

Every quote evaluated by `scripts/quote_pricing_engine.py evaluate` must pass three structural protections:
1. **Explicit `notIncluded` list**: Name at least one concrete boundary item a reasonable buyer might assume is included (e.g., third-party licenses, data migration beyond 50k rows, crane/lift access, custom ERP connectors).
2. **Customer-visible assumptions with change-order consequence**: Any assumption that affects cost or schedule (site access, client data cleanliness, sign-off turnaround) must live in `customerVisibleAssumptions` with its pricing/schedule adjustment stated neutrally—never hidden only in internal chat.
3. **Physical separation of internal risk notes**: Blunt margin warnings, floor prices, and buyer risk commentary belong solely in `internalRiskNotes` / `lines[].costUnit` (surfaced to the principal in chat/review), **never** written into `--client-out` or board JSON.
4. **Deposit & payment baseline**: Compare `depositPct` against `sales-config.json`'s `standardDepositPct` (default `30%`, or `50%` for material-heavy work). Softening deposit below standard triggers `deposit_below_baseline` so cash flow is never quietly eroded.

## 3. RFP / Bid 5-Item Go/No-Go Gate (Before Drafting)

Before investing hours into an RFP, tender, or grant response, populate `goNoGoChecklist` (see `references/checklists-and-scoring.md`):
- **Hard disqualifiers (Checks 1 & 2)**: `eligibility_met` (entity type, registration, certifications, geography) and `mandatory_qualifications_met` ("must/shall" past performance, licenses, insurance limits, bonding). **Any `fail` on Checks 1 or 2 forces `verdict: "NO-BID"`**—`quote_pricing_engine.py` blocks client quote export (`rfp_no_bid_disqualified`) so nobody wastes an evening on an unwinnable bid.
- **Feasibility & odds (Checks 3–5)**: `compliance_mechanics_feasible` (portal registration, submission deadline working backwards, required forms), `delivery_capacity_confirmed` (staff & cash flow to deliver if won), and `fit_and_win_odds_justified` (incumbent lock-in vs. cost-to-bid). Record every no-bid with its reason so recurring solicitations are screened in seconds next cycle.

## 4. Mandatory 7-Item Pre-Send Quote Checklist

Every quote draft must populate all 7 items of `quoteChecklist` (`pass` / `flag` / `fail` + non-empty evidence note):
`no_invented_rates`, `not_included_present`, `assumptions_customer_visible`, `deposit_meets_baseline`, `validity_date_set`, `internal_risk_separated`, `comparable_anchored`.
- Any `fail` forces `quoteTier == "RED"` and blocks `send_quote` unless fixed (and `MISSING_RATE` / `NO-BID` can never be waived silently).

## 5. Win / Loss Outcome Capture (Closing the Loop)

After every sent quote resolves, call `quote_pricing_engine.py record-outcome`:
- Capture `won`, `lost`, or `no_response`, `finalPrice`, optional `competitorPrice`, `category`, and concise `reason`.
- Won quotes become verified comparables; lost quotes with competitor pricing sharpen the next quote immediately.
