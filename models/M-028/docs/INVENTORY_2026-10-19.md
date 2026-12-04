# M-028 data inventory — data as of 2026-10-16, run 2026-10-19 (models/M-028/code/inventory.py; disk only, no network)

Gate: **STOP** — usable target span < 15 y in 13 of 22 markets with the on-disk ETF proxy (14 strict); STOP above 11.

Span = years where composite and USD leg both exist with no hole > 31 d. 'cap' = first bar is a seeder request limit (TradingView holds older bars); 'vendor' = TradingView's own first bar. CPI·pol·ToT = first year of ECONOMICS IRYY · INTR · TOT.

| Market | Composite (first, start) | USD leg (first) | Span y | ETF on disk (y) | 2Y | 10Y | CPI·pol·ToT | Gaps / stale |
|---|---|---|---|---|---|---|---|---|
| US | SPX 1990-12 cap | USD | 35.8 | SPY (33.7) | 1998-12 | 1996-11 | 1914·1971·1967 | none |
| India | NIFTY 1998-07 cap | USDINR 1999-11 | 26.9 | INDA (14.7) | 2016-02 | 1998-02 | 2011·2000·2000 | 10Y hole 33 d from 2004-01 |
| Japan | NI225 1998-03 cap | USDJPY 2003-09 | 23.1 | — | 2016-07 | 2006-02 | 1958·1972·1960 | none |
| Korea | KOSPI 1998-06 cap | USDKRW 1991-09 | 28.3 | — | 2016-07 | 2000-10 | 1966·1999·1990 | 10Y hole 34 d from 2003-02 |
| Hong Kong | HSI 2002-06 cap | USDHKD 1980-04 | 24.3 | — | 2016-08 | 2016-09 | 1981·1998·1982 | none |
| Taiwan | TAIEX 1986-05 vendor | USDTWD 2003-09 | 23.1 | — | 2016-08 | 2016-07 | 1960·2000·1981 | none |
| Canada | TSX 2016-05 cap | CAD 2019-06 | 7.3 | — | 2016-03 | 2016-03 | 1915·1990·1986 | none |
| Singapore | STI 1998-12 cap | USDSGD 1999-11 | 26.9 | EWS (27.9) | 2016-06 | 1999-01 | 1976·2016·1978 | none |
| UK | UKX 2016-06 cap | BXY 2007-01 | 10.3 | — | 2016-05 | 2016-05 | 1989·1971·1970 | ToT stale since 2018-04 |
| Germany | DAX† 2016-06 cap | EURUSD 2003-09 | 10.3 | — | 2016-06 | 1997-11 | 1950·1998·1962 | 10Y hole 369 d from 1998-12; pol stale since 2025-09 |
| France | PX1 2016-07 cap | EURUSD 2003-09 | 10.2 | — | 2016-07 | 2016-06 | 1958·1998·1999 | pol stale since 2025-09; ToT stale since 2022-05 |
| Switzerland | SMI 2016-05 cap | SXY 2007-05 | 10.4 | — | 2016-04 | 2016-04 | 1956·2000·1973 | none |
| Netherlands | AEX 2016-07 cap | EURUSD 2003-09 | 10.2 | — | 2016-06 | 2016-07 | 1971·1998·1990 | pol stale since 2025-09 |
| Italy | FTSEMIB 2016-06 cap | EURUSD 2003-09 | 10.3 | — | 2016-06 | 2016-05 | 1958·1998·1988 | pol stale since 2025-09 |
| Spain | IBC 2016-07 cap | EURUSD 2003-09 | 10.2 | — | 2016-06 | 2016-06 | 1955·1998·2005 | pol stale since 2025-09 |
| Sweden | OMXS30 2016-05 cap | SEK 2019-06 | 7.3 | — | 2015-12 | 2016-08 | 1980·1994·1990 | 2Y hole 154 d from 2022-10 |
| Denmark | OMXC25 2016-12 vendor | DKK 2019-06 | 7.3 | — | 2016-04 | 2016-03 | 1981·1987·1995 | none |
| Norway | OBX† 2016-05 cap | NOK 2019-06 | 7.3 | — | 2016-04 | 2016-04 | 1950·1991·1980 | none |
| Poland | WIG20 2016-05 cap | PLN 2019-06 | 7.3 | — | 2016-04 | 2016-04 | 1992·1998·1997 | ToT stale since 2026-05 |
| Finland | OMXH25 2016-05 cap | EURUSD 2003-09 | 10.4 | — | 2016-04 | 2016-04 | 1961·1998·1995 | pol stale since 2025-09 |
| Australia | XJO 2016-06 cap | AUDUSD 2003-09 | 10.3 | EWA (30.6) | 2016-09 | 2016-09 | 1951·1990·1981 | none |
| China | 000300 2005-08 vendor | USDCNY 1981-01 | 21.2 | — | 2015-12 | 2002-06 | —·—·— | no CPI; no pol; no ToT |

† total-return index (dividends reinvested); every other composite is a price index.

## Daily-series gaps over 10 calendar days (composite, USD leg, 2Y, 10Y)

- US: none
- India: IN10Y: 2 (max 33 d 2004-01-01→2004-02-03)
- Japan: NI225: 1 (max 11 d 2019-04-26→2019-05-07); JP02Y: 1 (max 11 d 2019-04-26→2019-05-07); JP10Y: 1 (max 11 d 2019-04-26→2019-05-07)
- Korea: KOSPI: 1 (max 11 d 2017-09-29→2017-10-10); USDKRW: 1 (max 12 d 1998-02-13→1998-02-25); KR10Y: 15 (max 34 d 2003-02-05→2003-03-11)
- Hong Kong: none
- Taiwan: TAIEX: 21 (max 13 d 2023-01-17→2023-01-30); TW02Y: 1 (max 12 d 2019-01-30→2019-02-11); TW10Y: 1 (max 12 d 2019-01-30→2019-02-11)
- Canada: none
- Singapore: none
- UK: none
- Germany: DE10Y: 4 (max 369 d 1998-12-30→2000-01-03)
- France: none
- Switzerland: none
- Netherlands: none
- Italy: none
- Spain: none
- Sweden: SE02Y: 4 (max 154 d 2022-10-14→2023-03-17)
- Denmark: none
- Norway: none
- Poland: none
- Finland: none
- Australia: none
- China: 000300: 6 (max 13 d 2006-01-24→2006-02-06); CN02Y: 3 (max 11 d 2023-09-28→2023-10-09); CN10Y: 4 (max 14 d 2003-09-26→2003-10-10)

## Context stores

Constituent panel data/ohlcv.parquet (today's listed names only, survivor-biased), 10th-pct / median first bar: Australia 2015-06/2016-05; Canada 2014-01/2016-03; China 2015-06/2016-01; Denmark 2016-03/2016-04; Europe 2016-07/2016-07; Finland 2016-04/2016-04; France 2016-06/2016-07; Germany 2016-05/2016-06; Hong Kong 2015-10/2016-10; India 2016-01/2016-03; Italy 2016-06/2016-06; Japan 2015-12/2015-12; Korea 2015-12/2016-07; Netherlands 2016-07/2016-07; Norway 2016-04/2016-04; Poland 2016-04/2016-04; Singapore 2013-08/2016-04; Spain 2016-06/2016-06; Sweden 2016-04/2016-04; Switzerland 2016-04/2016-04; Taiwan 2015-11/2015-11; UK 2016-05/2016-05; US 2016-03/2016-07
Valuation snapshots data/valuation_history.parquet: 2026-08-22 → 2026-10-16, 43 dates — too short to train on.
Commodity legs (xasset_history): CL1! 1983-03; BRN1! 1989-03; NG1! 1990-04; HG1! 1988-07; GC1! 1979-01; ZS1! 1979-02; ZW1! 1979-02; ZC1! 1979-01; BCOM 1991-01
Same symbol in two stores: 20 checked, 0 with a close differing by > 0.5 % on a shared date.
FX legs vs engine_fx's independent series (shared days since 2019): USDINR ok; USDJPY ok; JXY ok — 2 day(s) off > 0.5 %: 2019-09-06 (0.6 %), 2025-04-22 (0.8 %); USDKRW ok; USDHKD ok; USDTWD ok; USDSGD ok; BXY ok — 2 day(s) off > 0.5 %: 2019-12-12 (2.3 %), 2022-09-30 (8.6 %); EURUSD ok; EXY ok — 6 day(s) off > 0.5 %: 2019-08-09 (0.5 %), 2020-03-20 (0.5 %), 2022-09-09 (0.5 %), 2023-04-28 (0.5 %), 2023-05-05 (0.5 %), 2025-04-22 (0.6 %); SXY ok — 5 day(s) off > 0.5 %: 2022-07-22 (0.8 %), 2024-11-05 (0.5 %), 2025-04-22 (0.6 %), 2026-03-13 (0.5 %), 2026-06-17 (0.8 %); AUDUSD ok; AXY ok — 2 day(s) off > 0.5 %: 2020-03-12 (0.9 %), 2020-04-16 (0.5 %); USDCNY ok; USDCNH CHECK — 68 day(s) off > 0.5 %: 2019-08-01 (0.8 %), 2019-08-05 (0.8 %), 2019-08-07 (0.8 %), 2019-08-08 (0.5 %), 2019-08-12 (0.6 %), 2019-10-04 (0.6 %).
