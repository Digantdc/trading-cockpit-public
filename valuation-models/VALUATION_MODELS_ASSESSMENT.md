# Company valuation models — assessment, comparison, and the build (2026-09-02)

## 0. The prompt, sharpened

Original ask, restated the way it will actually be answered:

> The ◆ Capital face values every company with one engine (reverse DCF + forward DCF). That engine
> has known limits — it cannot value banks, insurers or REITs at all, and it is unreliable on
> cyclicals and pre-profit growth names. Survey the complete set of valuation methods (income,
> market, asset-based, and the specialised ones: residual income, EVA, real options, SOTP,
> liquidation, VC method, contingent claims). For each: what it computes, what it needs, where it
> works, where it fails, and whether the data this platform already has can compute it. Then say
> which method is best for each *type* of business (cyclical, high-growth, manufacturing, financial
> sub-types, REIT, utility, staples, pharma/biotech, tech, distressed, conglomerate) — best meaning
> *measured to rank forward returns*, not textbook-preferred. Decide where the models should live
> (inside ◆ Capital, or a better surface), how a user picks a model (a dropdown: Auto = best model
> per business type, or force one model on every row), and build it on localhost:8799 behind the
> deploy hold. Keep the work resumable across sessions (state file). The purpose is investment
> edge: a valuation surface that makes the buy/avoid decision better than the one-model version.

Three things the original prompt left open, and the choices made:
1. "Best" is defined by measured rank-IC / t-stat on this platform's own 8-year US history
   (VALUATION_MODEL_ASSESSMENT.md, 2026-08-23), not by textbook preference. Where nothing
   measures, the face says "no measured edge" rather than decorating a column.
2. "Dashboards per model" is delivered as one face with a model dropdown, not N faces — same
   table, the dropdown swaps the model band. That is the "toggle like Volume" request.
3. "Deploy" means localhost:8799 only; `.deploy-hold` is set, the public site is untouched.

## 1. Verdict in six lines

1. **Keep ◆ Capital as it is.** It is the audited reverse-DCF engine and the right primary for
   Industrials, Consumer Discretionary, Communication Services and (by default, not by evidence)
   IT and Materials. It stays untouched.
2. **Put the other models on a new ◇ Models face, not inside Capital.** Capital is already 23
   columns and its columns (FDep, Hurdle, Perp g) only mean something for a DCF. A separate face
   with a model dropdown keeps both readable and lets every model be compared on one row.
3. **Nineteen models are buildable from data already on the tape** (TradingView scanner fields,
   zero new vendors, zero usage billing). **Eight are not** — precedent transactions, SOTP,
   rNPV/real options, VC method, replacement cost, P/AFFO, reserve NAV, relief-from-royalty —
   each for a data reason listed in §3, and the dropdown shows them greyed with that reason.
4. **Routing by business type beats any single model.** The measured winners are already known:
   banks on P/TBV + 7y-normalised P/E (t 3.41), utilities on yield + normalised EV/EBITDA
   (t 3.29), staples on yield + EV/Gross Profit (t 3.70), REITs on warranted book (t 2.59),
   insurers on P/CFO (t 3.28), lenders and consumer-discretionary on Graham (t 2.27 / 2.32).
5. **Disagreement between models is itself a signal.** The face carries a consensus upside
   (median across applicable models), agreement share and dispersion. A name every model calls
   cheap is a different animal from one the DCF alone calls cheap.
6. **Edge is claimed only where measured.** Heat and verdicts render only on `edge`-tier routes;
   everything else renders plain. The chronological-split gate (test-half t ≥ 2) is
   pre-registered and still pending — full-sample evidence is what ships today.

## 2. What ◆ Capital does today, and where it breaks

| | Advantage | Limitation |
|---|---|---|
| Reverse DCF (Exit ×, Req g, Hurdle, Perp g) | Turns price into a growth claim that can be checked against history — the PM question as a number | Undefined for banks/insurers/REITs (EV and FCF are not meaningful); level is fragile to WACC (+1pp WACC → +7.7pp Req g); rank is robust |
| Forward DCF (Expectations panel) | Same engine run forwards on a slider, break-even marked | Terminal carries 70-80% of value; cyclicals feed it peak or trough cash flow; pre-profit growth names have nothing to discount |
| ROIC−WACC, FDep, WACC, CoD | Value-creation spread and confidence gates | Coverage: Financials 0%, Real Estate 0%, Utilities 25%, Health Care 33% — the sector medians for those were built on a fraction of names |

So the gap is not "the DCF is wrong", it is "one third of the tape has no model at all, and
another third is on a model that is not the best one for its business type".

## 3. The model library — every method, what it needs, where it works

Approach labels follow the standard taxonomy (income / market / asset) plus the specialised
methods the Valutico list and CFA curriculum add. "Buildable" = computable tonight from the
scanner fields already pulled plus the ones added by `engine_valuation_models.py`.

### Income approach (value = discounted future economic benefit)

| Model | Computes | Needs | Strength | Weakness | Best for | Buildable |
|---|---|---|---|---|---|---|
| Reverse DCF (`rdcf`, existing) | Growth/exit multiple the price requires | FCF, EBIT, WACC, ROIC | Falsifiable claim, no forecast needed | Meaningless where EV is meaningless; WACC-fragile in level | Industrials, discretionary, comm. services, IT | yes (◆ Capital) |
| Forward DCF at own history (`dcf_fv`) | Fair value if the company keeps growing at its trailing 5y rate | same + Hurdle base | Anchored on measured growth, not a typed number | Same terminal dependence; useless on cyclicals/pre-profit | Stable compounders, manufacturing | yes |
| Earnings power value (`epv`, Greenwald) | EV = NOPAT / WACC, zero growth | EBIT, tax, WACC | Separates "what the franchise earns now" from "growth you are paying for" | Ignores growth entirely; needs mid-cycle EBIT for cyclicals | Manufacturing, mature cyclicals, moat checks | yes |
| Capitalised earnings | Earnings / cap rate | earnings, cap rate | Simplest income model | Same as EPV with a hand-picked rate — EPV supersedes it | Small stable businesses | folded into EPV |
| Dividend discount (`ddm`, Gordon) | DPS×(1+g)/(COE−g) | DPS, payout, ROE, COE | Cash the shareholder actually gets | Payers only; zero-filling non-payers turns the IC negative (measured) | Utilities, staples, REIT payers, comm. services | yes, payers only |
| Residual income (`rim`, Ohlson) | Book + PV of (ROE−COE)×book | BVPS, ROE, COE | Works where FCF fails; book is the binding constraint | Clean-surplus violations; g near COE explodes | Banks, insurers, REITs | yes |
| Economic value added (`eva`) | Firm-level residual income: IC + PV of (ROIC−WACC)×IC | IC, ROIC, WACC | Directly prices the ROIC−WACC spread Capital already shows | Same ROIC measurement issues (goodwill, leases) | Capital-intensive manufacturing | yes |
| Graham formula (`graham`) | EPS×(8.5+2g)×4.4/Y | EPS, 5y growth, AAA yield | Measured to work on lenders (t 2.27) and consumer discretionary (t 2.32) | Crude; trailing-EPS version is the one that works, normalised is worse | Lenders, consumer discretionary | yes |
| Normalised (mid-cycle) earnings (`pe_n7`, `cca_ebitda_n5`) | Peer multiple × 7y-median EPS / 5y-median EBITDA | EPS/EBITDA fiscal history | Removes cycle position | Destroys the signal on Industrials (measured t 0.13) — only use where measured | Banks, utilities, cyclical energy/materials | yes |
| Risk-adjusted DCF / rNPV | Trial-probability-weighted DCF | PTRS by phase | The right model for biotech | PTRS is a licensed dataset; nothing ranks loss-making biotech (best IC 0.074) | Biotech | **no** — flag only |

### Market approach (value = what comparable assets trade or transact at)

| Model | Computes | Needs | Strength | Weakness | Best for | Buildable |
|---|---|---|---|---|---|---|
| Comparable companies — EV/EBITDA (`cca_ebitda`) | Peer-median multiple × own EBITDA → equity | EBITDA, net debt, sector×market peers | Capital-structure neutral, the M&A yardstick | Circular in a mispriced sector; meaningless for financials | Industrials, developers, mature tech | yes |
| — EV/Sales (`cca_sales`) | same on revenue | revenue | Survives losses | Ignores margin differences entirely | Pre-profit growth, health care secondary | yes |
| — EV/Gross Profit (`cca_gp`) | same on gross profit | gross profit | **Best model nobody names**: wins Staples (IC 0.133) and Health Care (0.108), 91-100% computable | Not in any textbook list | Staples, health care, industrials secondary | yes |
| — P/E (`cca_pe`) | peer P/E × EPS | EPS | Universal, growth-aware | Accounting noise, negative EPS | Asset managers, general context | yes |
| — P/B (`cca_pb`) | peer P/B × BVPS | BVPS | Asset backing | Intangibles invisible | Context only; warranted book is better | yes |
| — P/CFO (`cca_cfo`) | peer P/CFO × CFO/share | CFO | Insurers (t 3.28) and energy (DACF proxy) | CFO swings with working capital | Insurers, energy | yes |
| — FCF yield (`cca_fcf`) | peer yield × FCF/share | FCF | Cash-based | Capex timing | Context | yes |
| PEG (`peg`) | peer PEG × own growth → fair P/E | P/E, EPS growth | Growth-adjusted | Growth is the noisiest input on the tape | GARP screens | yes, context |
| Precedent transactions | Deal multiples × own metric | M&A deal database | Includes control premium | No deal feed on this platform; stale by construction | M&A | **no** |
| Market capitalisation | Price × shares | — | Trivial | Not a valuation, a fact | — | exists |

### Asset-based approach (value = what the assets are worth)

| Model | Computes | Needs | Strength | Weakness | Best for | Buildable |
|---|---|---|---|---|---|---|
| Warranted P/TBV (`ptbv`) | (ROTCE−g)/(COE−g) × TBVPS | TBVPS, ROTCE, COE | The bank model: paired with 7y P/E it is the best result in the whole study (t 3.41) | Only where book is the binding constraint | Banks, insurers secondary, lenders secondary | yes |
| P/NAV (`pnav`) | fair = 1.0 × NAV | BVPS | The BDC/closed-end convention | Nothing else is computable for them (11% have 5y EPS) | BDCs | yes |
| Book value | assets − liabilities | balance sheet | Floor, simple | Ignores intangibles and earnings | Baseline only | folded into P/B |
| Net-net / NCAV (`ncav`) | (current assets − total liabilities)/share | current assets, liabilities | Liquidation floor; the "below net cash" tail effect in biotech is +35pp/yr Q5−Q1 | Not monotonic — a flag, not a rank | Distressed, cash-shell biotech | yes, as flag + floor |
| Liquidation value | forced-sale asset values | appraisal | Worst case | Needs asset-level marks | Bankruptcy | NCAV proxy only |
| Replacement cost / Tobin's q | EV / replacement cost of assets | asset marks | Long-run anchor | No replacement-cost feed; net PP&E is a poor proxy | Real assets | **no** (q-ratio context possible later) |
| Reserve NAV | PV of 1P/2P reserves | reserve reports | The E&P standard | Not on any feed; book proxy measures t 0.87 | E&P | **no** |
| P/AFFO | price / adjusted FFO | FFO (non-GAAP) | The REIT standard | FFO is not in the XBRL taxonomy or the scanner; CFO proxy measures t 0.61 | REITs | **no** — warranted book instead |

### Specialised

| Model | Buildable | Why / why not |
|---|---|---|
| Sum-of-the-parts | **no** | needs segment financials; no segment feed |
| Real options | **no** | needs PTRS or project-level optionality data |
| VC method | not applicable | public equities |
| Contingent claims (Merton) | possible later | equity vol + leverage → distance to default; a risk overlay, not a valuation |
| Intangible / relief-from-royalty | **no** | needs royalty-rate databases |
| Black-Scholes on options | exists elsewhere | the Options tab |

## 4. Best model by business type — measured, not preferred

> **Split-test update (2026-09-02, same day, `SPLIT_VALIDATION.md`).** The pre-registered
> chronological split (train fy2017-20, verdict on fy2021-24, t of the yearly ICs, BH q = 0.10 over
> 62 cells) was run after this table was written. **Only the bank pair keeps edge-tier heat**
> (test IC 0.169, t 8.9, +8.4pp/yr). Insurers, utilities, staples, consumer discretionary and
> communication services drop to *weak* (t 1.5-2.7, BH fail); lenders, REITs, energy, health care and
> industrials drop to *none*. Consensus (rank-averaging all models) beats the best single model in no
> route where an edge exists, so `Cons ↑` is a dispersion read-out, not a ranking signal. Two facts are
> recorded but deliberately not acted on, because picking a winner after seeing the test half is the
> overfit the split exists to prevent: utilities' 5y-normalised EV/EBITDA alone (t 9.2, +30.5pp/yr) and
> the IT `Exit ×` column of ◆ Capital (t 6.6 but only +1.8pp/yr). Utilities, staples and energy now
> score on the pairs this table pre-registered (they were shipped as singles at first). The face's
> heat and verdicts follow the split tiers, not the August column below.


| Business type | Primary | Secondary | Evidence (US, 8y, full sample) | Rejected |
|---|---|---|---|---|
| Banks & thrifts | P/TBV + 7y-normalised P/E, ROTCE gate | residual income | **IC 0.246, t 3.41, +12.5pp/yr** | DCF (undefined) |
| BDCs / closed-end | P/NAV | — | only model computable | SPAC shells excluded |
| Insurers & brokers | P/CFO | P/TBV | 0.129, t 3.28 | book alone 0.04 |
| Asset managers | earnings yield (P/E) | forward DCF | 0.106, t 1.11 (weak) | — |
| Leasing / consumer finance | Graham (normalised EPS) | P/TBV | 0.172, t 2.27, +24.8pp | — |
| REITs | warranted book (ROE/ROTCE vs P/B), dividend-coverage gate | DDM (payers) | ROTCE t 2.59 | P/AFFO (not buildable, proxy t 0.61) |
| Developers | EV/EBITDA | — | untested | — |
| Utilities | dividend yield (payers) + 5y-normalised EV/EBITDA | residual income | pair 0.209, t 3.29, +14.7pp | DDM alone 0.124 (growth term subtracts) |
| Consumer staples | dividend yield + EV/Gross Profit | EV/EBITDA 5y | pair 0.183, **t 3.70**, +14.3pp | DDM alone 0.112 |
| Energy | dividend yield + P/CFO | reverse DCF | pair 0.174, t 1.66, +14.4pp | NAV/P/TBV 0.067 t 0.87 |
| Health care (profitable) | EV/Gross Profit | EV/Sales | 0.108, t ≈ 1.3 (weak) | rDCF, real options |
| Biotech (loss-making) | none ranks — **below-net-cash flag only** | — | best IC 0.074, t 1.09; tail +35pp | everything |
| Industrials / manufacturing | reverse DCF (Capital) | EV/Gross Profit; EPV as a cycle check | EV/GP 0.074, t 1.61 | mid-cycle P/E 0.005, t 0.13 |
| Consumer discretionary | reverse DCF | Graham (trailing EPS) | Graham 0.103, t 2.32, +7.8pp | Graham on normalised EPS |
| Communication services | reverse DCF | DDM (payers only) | DDM 0.125, t 1.95, +23.5pp | zero-filled DDM (IC −0.016) |
| Information technology | reverse DCF | EV/Sales, EV/CFO (context) | nothing clears t 1.7 — **no measured edge** | — |
| Materials | reverse DCF | 5y-normalised EV/EBITDA (context) | best 0.048, t 0.71 — **no measured edge** | — |
| Cyclicals (any sector, top-third revenue volatility) | normalised EV/EBITDA or EPV | reverse DCF as a demand check | overlay; the DCF reads peak/trough | single-year multiples |
| High-growth / pre-profit | EV/Sales vs growth, reverse DCF (what growth is priced) | EV/Gross Profit | DCF fair value flagged unreliable | DDM, P/E, EPV |
| Conglomerates | SOTP (not buildable) → EV/EBITDA | — | — | — |
| Distressed | NCAV / net cash floor | Merton overlay (later) | tail effect only | DCF |

Read the t-stat column. Six routes clear t ≈ 2.2 and get heat and verdicts; the rest render as
context. That asymmetry is the product, not a gap.

## 5. Comparative analysis — the approaches against each other

- **Income models answer "what is it worth to an owner"; they fail when the cash flow is not
  the owner's** (banks: deposits are the raw material, not financing) **or is not stable**
  (cyclicals, pre-profit). Their advantage is that they are falsifiable: the reverse form turns
  the price into a growth claim.
- **Market models answer "what does the market pay for this kind of thing"; they fail when the
  peer group is wrong or the whole sector is mispriced.** Their advantage is coverage and
  robustness: EV/Gross Profit is computable on 91-100% of every sector and measured better
  than any income model in Staples and Health Care.
- **Asset models answer "what is the floor"; they fail on intangibles-heavy businesses.**
  Their advantage is that they are the *only* models that work where the balance sheet is the
  business — and that is where the strongest result in the study lives (banks, t 3.41).
- **Triangulation is the professional standard** (income + market + asset → a range, not a
  point). On this face that is the consensus band: median upside across applicable models,
  agreement share, dispersion. High dispersion is a research prompt, not a buy signal.
- **Every model is only as good as the growth or discount-rate input.** The DCF's level moves
  7.7pp of required growth per 1pp of WACC; DDM and RIM explode as g approaches the cost of
  equity. The engine caps g at the market's terminal bar, requires a 1pp spread, and reports
  the inputs beside every fair value so the number can be checked.

## 6. Where it lives and how it is used — the design decision

> **v2 (2026-09-02 evening) — the owner rejected v1 and the rejection was right.** v1 printed a fair value
> and an upside per model plus consensus columns. Fair values are always far from price (they are
> assumption machines), so nobody buys SNDK or MU off one, and consensus/agreement/dispersion carried
> nothing to act on. ◆ Capital is useful for the opposite reason: it never prints a fair value; it
> *inverts* the model — what does the price already assume, and does the business deliver it? v2
> inverts every model the same way. Each becomes a LENS with three numbers: what the price implies,
> what is delivered, and the hurdle (implied − delivered, positive = Demanding, Capital's sign):
>
> | Lens | Price implies | Delivered | Extra read |
> |---|---|---|---|
> | Dividend | dividend growth (exact Gordon inversion) | 5y DPS growth | what retained earnings can fund |
> | Book | the ROE / ROTCE required forever | actual ROE / ROTCE | P/B, P/TBV |
> | Cycle | P/E on 7-year mid-cycle earnings vs peers | where earnings sit vs mid-cycle (cycle position) | "priced on peak earnings" |
> | Peers | premium to route peers on the route's multiple | growth rank − multiple rank | PEG-implied growth vs forward EPS growth |
> | Earnings power | share of the price paying for growth (1 − EPV/EV) | — | franchise vs growth split |
> | Graham | EPS growth under Graham's formula | 5y EPS growth | — |
> | Competitive-advantage period | years of today's ROIC−WACC spread the price capitalises | ROIC−WACC | turnaround / below invested capital |
> | Floor | NCAV or net cash as % of price | — | downside protection |
>
> FV and upside survive only as grey context at the end of the lens band. Read uses Capital's
> vocabulary (Demanding / Priced low / In line / Peak earnings / Trough / Turnaround bet / Below IC /
> Floor). A cross-lens band (CAP years, growth share, cycle position, peer premium, floor) is on every
> row regardless of lens. The split test is re-run on the inverted metrics (`SPLIT_VALIDATION_V2.md`).
> Spec: `LENS_SPEC.md`.


**Chosen: a fourth face, ◇ Models, on the Companies tab (and the ▦ Metrics view), with a
model dropdown.** Auto routes each row to its business-type model and shows the model as a
chip; forcing a model applies it to every row so two models can be compared on the same names.

Alternatives considered and rejected:
- *Inside ◆ Capital.* Rejected: 23 columns already; Capital's own columns are DCF-specific;
  the audited engine should not be re-plumbed for models it cannot express.
- *One dashboard per model.* Rejected: nineteen faces nobody would toggle through; the
  dropdown gives every model its own view at zero navigation cost.
- *Inside ▦ Fundamentals.* Rejected: Fundamentals is descriptive (ratios, growth, quality);
  ◇ Models is normative (fair value, upside, verdict) and must be able to say "no edge".

Columns: Route · Model · Read · Score · Cons ↑ · Agree · N · Disp · then the selected model's
FV, Upside and its two-to-four inputs. Heat only on edge-tier routes.

## 7. Build — what shipped today (localhost), what is gated

Shipped later the same day: `split_validate.py` + `SPLIT_VALIDATION.md` (gate 1 below is DONE; the
engine reads `split_results.json` and falls back to August only if the file is absent), band headers
on the face (Route | Auto read | Consensus · all models | Model · selected), a forced-model
percentile column, and a one-line reading order above the table.

Shipped 2026-09-02 behind `.deploy-hold`:
- `pipeline/engine_valuation_models.py` → `web/data/valuation_models.json` (19 models,
  routes, consensus, sectors; wired after `fetch_valuation.py` in both run scripts).
- ◇ Models face + `#f-valmodel` dropdown + Guide copy in `web/`.
- This document, `STATE.md` for resumption.

Gated (pre-registered, not yet run):
1. **Chronological split validation** on every route's primary (train ≤ 2021, test 2022-26,
   date-clustered t). A route keeps heat only if test-half t ≥ 2. Route B (forward,
   out-of-sample) reads out from `valuation_history.parquet` once the new fields accumulate.
2. **Preferred-line and dual-class filters** before any book-based column is trusted at the top
   of a screen (ZIONP, BBD/BBDO).
3. **Sector aggregate rows for Financials** split by route (a median across five models is not
   a number).
4. Merton distance-to-default overlay; Tobin's q context; segment SOTP if a feed ever appears.

## 8. How to trade off it

- Start on Auto with Read = cheap, sort by Score; require Agree ≥ 0.6 and low Disp for a
  70%-sleeve value candidate; a cheap read on a no-edge route is not a signal.
- Cross with ◆ Capital: a name cheap on ◇ Models *and* with a negative Hurdle is the strongest
  combination the platform can express today.
- Never act on a fair value alone. It is a model output under stated inputs, not a forecast;
  the inputs sit in the same row so the claim can be rejected.
