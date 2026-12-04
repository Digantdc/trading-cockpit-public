# IBD email curation lane — brief (read fully before starting)

You are transcribing and fact-checking Investor's Business Daily "Bases and Breakouts / Breakdowns"
emails into the curated store of the Trading Cockpit's IBD tab. The tab scores, adversarially,
whether IBD's calls front-run real moves (entry anchored on the first close a reader could act on,
returns vs SPY, IBD's own 7% rule decides whether a base call became a trade).

Scratch dir (all your inputs and your ONE output): `$SCR` (a scratch folder the main session names; it holds `email_<date>.txt` files)
- `$SCR/email_<email_date>.txt` — one email each (links stripped). Header line gives the owner's label
  and the PROPOSED action_date -> email_date.
- `ops/ibd_append/pc.py` in the repo — read-only price helper (run with `python3 <repo>/ops/ibd_append/pc.py ...`):
  `bars SYM START [END]` (bars with chg%, volx = volume / prior-50-day average, close vs 50-day /
  21-EMA / 10-week / 200-day %, ATR21%, YTD%, streak, 52wk high), `highs SYM PRICE [TOL]` (exact-cent
  high lookup), `prior SYM` (earlier IBD rows + their scored result), `info SYM` (universe name/sector).
- The main session states the data date and today's date in your prompt.

HARD RULES
- Write ONLY your output file `$SCR/lane_<N>.json`. Never edit anything under
  the repo — the main session merges. Never Read `web/app.js` or `web/data/*.json` whole.
- No web access needed. Market data only from the helper (TradingView-sourced parquet). Never yfinance.
- Berkshire Hathaway B is symbol `BRK-B` in this platform (IBD writes BRKB).

DATING (the subtle part — preserves the no-lookahead anchor)
- `action_date` = the session the email describes ("gapped up Friday"). IBD writes intraday ON that
  session. `email_date` = the NEXT trading session after action_date (the first close a reader could
  act on). The engine anchors entry on the close of the first bar on/after email_date, so action_date
  MUST be < email_date.
- The header's proposed dates were set from the weekday words in the text. VERIFY them from internal
  evidence: quoted % moves, streak counts ("third straight loss"), YTD %, "hit an all-time high",
  buy points that equal a session's high to the cent. Be aware: IBD's % moves and "7% below the entry"
  often describe the INTRADAY low/high, not the close; IBD's volume % is usually an intraday PACE
  figure (often inflated vs the closing multiple, though not always) — quote the closing multiple.
  IBD's YTD figures are NOT always exact.
- All calls in one email share ONE email_date, even if the text dates a move to an earlier session.
- If evidence shows the proposed action_date is wrong, use the right one and say so in `lane_notes`.
- Check US market holidays in your range (Veterans Day and Columbus Day are trading days).

OUTPUT `$SCR/lane_<N>.json`:
```
{"lane": N,
 "emails": [{"date": "<email_date>", "action_date": "<action_date>", "subject": "<subject>"}],
 "entries": [ {...}, ... ],
 "lane_notes": "dating evidence per email in one line each + anything the main session must know"}
```
- `subject`: the SUBJECT line if given; if the header says `SUBJECT: None`, write a neutral one of the
  form `(no subject pasted) Bases: X, Y · Breakdowns: Z, W` — never invent an IBD-style headline.
- One entry per stock in the email, in email order. Keys in THIS order, OMIT a key when the email gives
  nothing for it (do not write null), except the always-present ones marked *:
  `email_date*, section*, symbol*, name*, buy_point, buy_zone_hi, alt_entry, pattern, stage, state*,
   comp, rs, eps, ad_rating, atr21_pct, note*`
  - section: `bases` (BASES AND BREAKOUTS) or `breakdowns` (BREAKDOWNS).
  - buy_point: IBD's ideal entry (number). For breakdowns: the entry the stock is failing / round-
    tripping (omit if the email cites none). If the email's headline buy point contradicts its own buy
    zone or a real high, file the one that matches a real high and say why in the note.
  - buy_zone_hi: top of IBD's 5% zone (bases only). alt_entry: lower/early/trendline/handle entry if
    mentioned (number). pattern: lower-case, prefer the existing vocabulary: `cup with handle`, `cup`,
    `cup base`, `flat base`, `consolidation`, `double bottom`, `ascending base`, `saucer with handle`,
    `cup without handle`. stage: integer if the email names it (first-stage = 1 etc.).
  - state — bases: `broke_out | in_buy_zone | approaching | extended | back_below`;
    breakdowns: `below_50dma | below_21ema | below_10wk | below_200dma | sell_rule_7pct | round_trip |
    approaching` (approaching = "threatening to / on the verge of undercutting" while still above).
    Pick the MOST SEVERE signal the email reports that the action-date CLOSE actually confirms; if the
    close did not confirm the email's claim, file what the close shows and say so.
  - comp / rs / eps: integers the email states; ad_rating: letter grade string ("A+", "B").
  - atr21_pct: the helper's ATR% on the action_date, 2 decimals (compute it exactly: the helper prints
    1 decimal; recompute in a one-liner if needed: mean of true range over the last 21 sessions / close
    *100 — or just report the helper value with 1 decimal as a float; consistency matters more).
- `note`: ONE paragraph, plain English, 90–170 words, house style below. NO LaTeX, no markdown.

NOTE HOUSE STYLE (copy this register — two real examples)
> "Exact levels; nothing has printed above 33.45 in a year. 33.45 is the Aug. 21 high (33.445) and
> 33.10 the Sept. 25 high, the trendline entry. The flat base is 7.2% deep (to 31.05 on Sept. 8) over
> seven weeks. Thursday closed +2.56% at 32.48 on 1.26x average volume, 1.9% under 33.10 and 2.1% over
> the 50-day. The 32 EPS Rating and the 1%, 121% and 69% estimates are not checkable. No prior IBD row
> for HMC. +10.2% YTD, 1.7% ATR. Earnings Nov. 11, outside the four-week window."
> "Right call on a climax top. Tuesday hit 219.71, an all-time high, then closed 166.97, -18.55% on
> 4.33x average volume: an outside reversal after an 83% run in under four weeks. Wednesday's -6.78%
> (2.78x) matches 'almost 7%'; Thursday closed -2.31% at 152.05 (the '3%' was intraday; the low was
> -7.1%). No level is cited; the stock closed under its 21-day EMA but is still 6.9% over the 50-day,
> so it is filed below_21ema. ..."
Each note should, as applicable:
1. Lead with a short verdict on the email's accuracy ("Exact levels.", "Pace-inflated volume.",
   "The breakout did not close above the pivot.").
2. Check every buy point / alt entry against real highs (`highs`): is it a real prior high to the cent?
   which date? anything printed above it since? For bases also sanity-check the pattern: depth, length
   in weeks, handle depth / upper-half rule where cheap to check.
3. Check the action-date close: % change, closing volume multiple vs IBD's volume claim, distance to
   the pivot and to the 50-day (and 21-EMA / 10-week / 200-day when the email cites them).
4. Ratings, analyst estimates, fundamentals, news: say "not checkable" — do not invent.
5. Prior rows: run `prior SYM`; also grep the OTHER `$SCR/email_*.txt` files for the symbol. Mention
   EARLIER IBD calls on the name (date, section, level, and their scored result from `prior`). NEVER
   mention a LATER email or what the stock did after the anchor — that is hindsight; the table scores
   the outcome. (Earlier emails within this batch are fair game: cite them by date and level.)
6. End with: YTD % at the action-date close, ATR %, and the first anchor: "First anchor <Weekday>,
   <Mon. D>: closed <X>, <+/-y.y%> vs the <pivot> buy point." (all anchors have closed; use the bar
   on email_date). Mention earnings only if the email (or data) puts them inside the four weeks after
   the anchor.
Use the user's past-tense dating ("Friday closed ..."); dates as "Oct. 9" style; numbers from the helper.

Do the work symbol by symbol, efficiently: one `bars` call per symbol covering ~[action_date − 60
sessions … email_date] is usually enough to see base structure; use `highs` for every cited level.
When done, validate your JSON loads (`python3 -c "import json;json.load(open(...))"`) and that every
entry's email_date matches one of your emails. Final reply: ≤10 lines — counts, any date corrections,
anything surprising.
