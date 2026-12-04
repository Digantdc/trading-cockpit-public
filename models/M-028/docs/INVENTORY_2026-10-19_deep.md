# M-028 data inventory — data as of 2026-10-16, run 2026-10-19 (models/M-028/code/inventory.py; disk only, no network)

Gate: **PASS** — usable target span < 15 y in 1 of 22 markets with the on-disk ETF proxy (2 strict); STOP above 11.

Span = years where composite and USD leg both exist with no hole > 31 d. 'cap' = first bar is a seeder request limit (TradingView holds older bars); 'vendor' = TradingView's own first bar. CPI·pol·ToT = first year of ECONOMICS IRYY · INTR · TOT.

| Market | Composite (first, start) | USD leg (first) | Span y | ETF on disk (y) | 2Y | 10Y | CPI·pol·ToT | Gaps / stale |
|---|---|---|---|---|---|---|---|---|
| US | SPX 1990-12 cap | USD | 35.8 | SPY (33.7) | 1998-12 | 1996-11 | 1914·1971·1967 | none |
| India | NIFTY 1998-07 cap | USDINR 1999-11 | 26.9 | INDA (14.7) | 2008-01 | 1998-02 | 2011·2000·2000 | 10Y hole 33 d from 2004-01 |
| Japan | NI225 1998-03 cap | USDJPY 2003-09 | 23.1 | EWJ (30.6) | 2006-07 | 2006-02 | 1958·1972·1960 | none |
| Korea | KOSPI 1998-06 cap | USDKRW 1991-09 | 28.3 | EWY (26.4) | 1998-06 | 2000-10 | 1966·1999·1990 | 10Y hole 34 d from 2003-02 |
| Hong Kong | HSI 2002-06 cap | USDHKD 1980-04 | 24.3 | EWH (30.6) | 2016-04 | 1998-01 | 1981·1998·1982 | none |
| Taiwan | TAIEX 1986-05 vendor | USDTWD 2003-09 | 23.1 | EWT (26.3) | 2016-04 | 2016-04 | 1960·2000·1981 | none |
| Canada | TSX 1980-07 vendor | USDCAD 1980-06 | 46.2 | EWC (30.6) | 1986-01 | 1986-01 | 1915·1990·1986 | 2Y hole 1811 d from 1989-03; 10Y hole 2847 d from 1986-05 |
| Singapore | STI 1998-12 cap | USDSGD 1999-11 | 26.9 | EWS (27.9) | 1997-04 | 1999-01 | 1976·2016·1978 | 2Y hole 91 d from 1997-04 |
| UK | UKX 1988-04 vendor | GBPUSD 1980-06 | 38.5 | EWU (30.6) | 1994-01 | 1979-12 | 1989·1971·1970 | 2Y hole 81 d from 2014-05; 10Y hole 1479 d from 1990-01; ToT stale since 2018-04 |
| Germany | DAX† 1979-03 cap | EURUSD 2003-09 | 23.1 | EWG (30.6) | 1980-01 | 1997-11 | 1950·1998·1962 | 2Y hole 78 d from 2014-05; 10Y hole 369 d from 1998-12; pol stale since 2025-09 |
| France | PX1 1987-12 vendor | EURUSD 2003-09 | 23.1 | EWQ (30.6) | 2016-07 | 1986-01 | 1958·1998·1999 | 10Y hole 1336 d from 1990-06; pol stale since 2025-09; ToT stale since 2022-05 |
| Switzerland | SMI 1988-01 vendor | USDCHF 1980-06 | 38.4 | EWL (30.6) | 1995-01 | 1994-02 | 1956·2000·1973 | idx hole 33 d from 1988-04 |
| Netherlands | AEX 1993-05 vendor | EURUSD 2003-09 | 23.1 | EWN (30.6) | 2016-06 | 1993-01 | 1971·1998·1990 | 10Y hole 534 d from 2013-03; pol stale since 2025-09 |
| Italy | FTSEMIB 2003-11 vendor | EURUSD 2003-09 | 23.0 | EWI (30.6) | 2016-06 | 1999-01 | 1958·1998·1988 | 10Y hole 103 d from 2014-11; pol stale since 2025-09 |
| Spain | IBC 1990-01 vendor | EURUSD 2003-09 | 23.1 | EWP (30.6) | 2016-06 | 1994-02 | 1955·1998·2005 | 10Y hole 103 d from 2014-11; pol stale since 2025-09 |
| Sweden | OMXS30 1986-09 vendor | USDSEK 1980-04 | 40.0 | EWD (30.6) | 2012-08 | 2012-09 | 1980·1994·1990 | 2Y hole 154 d from 2022-10 |
| Denmark | OMXC25 2016-12 vendor | USDDKK 1980-05 | 9.8 | EDEN (14.7) | 1994-02 | 1994-02 | 1981·1987·1995 | 2Y hole 351 d from 2004-07; 10Y hole 351 d from 2004-07 |
| Norway | OBX† 1993-10 vendor | USDNOK 1980-04 | 33.0 | ENOR (14.7) | 1994-02 | 1994-02 | 1950·1991·1980 | 2Y hole 862 d from 1995-05; 10Y hole 268 d from 2010-07 |
| Poland | WIG20 1994-04 vendor | USDPLN 1993-06 | 32.5 | EPOL (16.4) | 2016-04 | 2016-03 | 1992·1998·1997 | ToT stale since 2026-05 |
| Finland | OMXH25 1997-01 vendor | EURUSD 2003-09 | 23.1 | EFNL (14.7) | 2016-04 | 1994-05 | 1961·1998·1995 | 10Y hole 399 d from 1996-10; pol stale since 2025-09 |
| Australia | XJO 2016-06 cap | AUDUSD 2003-09 | 10.3 | EWA (30.6) | 1979-12 | 1979-12 | 1951·1990·1981 | 2Y hole 35 d from 1980-10; 10Y hole 35 d from 1980-10 |
| China | 000300 2005-08 vendor | USDCNY 1981-01 | 21.2 | FXI (22.0) | 2004-03 | 2002-06 | 1986·2013·1993 | 2Y hole 823 d from 2004-03 |

† total-return index (dividends reinvested); every other composite is a price index.

## Daily-series gaps over 10 calendar days (composite, USD leg, 2Y, 10Y)

- US: none
- India: IN10Y: 2 (max 33 d 2004-01-01→2004-02-03)
- Japan: NI225: 1 (max 11 d 2019-04-26→2019-05-07); JP02Y: 1 (max 11 d 2019-04-26→2019-05-07); JP10Y: 1 (max 11 d 2019-04-26→2019-05-07)
- Korea: KOSPI: 1 (max 11 d 2017-09-29→2017-10-10); USDKRW: 1 (max 12 d 1998-02-13→1998-02-25); KR02Y: 6 (max 20 d 2002-01-16→2002-02-05); KR10Y: 15 (max 34 d 2003-02-05→2003-03-11)
- Hong Kong: none
- Taiwan: TAIEX: 21 (max 13 d 2023-01-17→2023-01-30); TW02Y: 1 (max 12 d 2019-01-30→2019-02-11); TW10Y: 1 (max 12 d 2019-01-30→2019-02-11)
- Canada: CA02Y: 1 (max 1811 d 1989-03-31→1994-03-16); CA10Y: 1 (max 2847 d 1986-05-30→1994-03-16)
- Singapore: SG02Y: 2 (max 91 d 1997-04-18→1997-07-18)
- UK: GB02Y: 4 (max 81 d 2014-05-02→2014-07-22); GB10Y: 3 (max 1479 d 1990-01-08→1994-01-26)
- Germany: DE02Y: 73 (max 78 d 2014-05-05→2014-07-22); DE10Y: 4 (max 369 d 1998-12-30→2000-01-03)
- France: FR10Y: 3 (max 1336 d 1990-06-07→1994-02-02)
- Switzerland: SMI: 6 (max 33 d 1988-04-28→1988-05-31); CH02Y: 1 (max 16 d 1995-01-11→1995-01-27)
- Netherlands: NL10Y: 5 (max 534 d 2013-03-27→2014-09-12)
- Italy: IT10Y: 7 (max 103 d 2014-11-07→2015-02-18)
- Spain: ES10Y: 9 (max 103 d 2014-11-07→2015-02-18)
- Sweden: SE02Y: 5 (max 154 d 2022-10-14→2023-03-17); SE10Y: 2 (max 25 d 2015-12-14→2016-01-08)
- Denmark: DK02Y: 3 (max 351 d 2004-07-07→2005-06-23); DK10Y: 3 (max 351 d 2004-07-07→2005-06-23)
- Norway: NO01Y: 7 (max 862 d 1995-05-16→1997-09-24); NO10Y: 2 (max 268 d 2010-07-07→2011-04-01)
- Poland: none
- Finland: FI10Y: 2 (max 399 d 1996-10-22→1997-11-25)
- Australia: AU02Y: 2 (max 35 d 1980-10-01→1980-11-05); AU10Y: 2 (max 35 d 1980-10-01→1980-11-05)
- China: 000300: 6 (max 13 d 2006-01-24→2006-02-06); CN02Y: 4 (max 823 d 2004-03-01→2006-06-02); CN10Y: 4 (max 14 d 2003-09-26→2003-10-10)

## Context stores

Constituent panel data/ohlcv.parquet (today's listed names only, survivor-biased), 10th-pct / median first bar: Australia 2015-06/2016-05; Canada 2014-01/2016-03; China 2015-06/2016-01; Denmark 2016-03/2016-04; Europe 2016-07/2016-07; Finland 2016-04/2016-04; France 2016-06/2016-07; Germany 2016-05/2016-06; Hong Kong 2015-10/2016-10; India 2016-01/2016-03; Italy 2016-06/2016-06; Japan 2015-12/2015-12; Korea 2015-12/2016-07; Netherlands 2016-07/2016-07; Norway 2016-04/2016-04; Poland 2016-04/2016-04; Singapore 2013-08/2016-04; Spain 2016-06/2016-06; Sweden 2016-04/2016-04; Switzerland 2016-04/2016-04; Taiwan 2015-11/2015-11; UK 2016-05/2016-05; US 2016-03/2016-07
Valuation snapshots data/valuation_history.parquet: 2026-08-22 → 2026-10-16, 43 dates — too short to train on.
Commodity legs (xasset_history): CL1! 1983-03; BRN1! 1989-03; NG1! 1990-04; HG1! 1988-07; GC1! 1979-01; ZS1! 1979-02; ZW1! 1979-02; ZC1! 1979-01; BCOM 1991-01
Same symbol in two stores: 65 checked, 1 with a close differing by > 0.5 % on a shared date: TVC:SE02Y (median 0.0000, max 0.065).
FX legs vs engine_fx's independent series (shared days since 2019): USDINR ok; USDJPY ok; JXY ok — 2 day(s) off > 0.5 %: 2019-09-06 (0.6 %), 2025-04-22 (0.8 %); USDKRW ok; USDHKD ok; USDTWD ok; USDCAD ok; USDSGD ok; GBPUSD ok; BXY ok — 2 day(s) off > 0.5 %: 2019-12-12 (2.3 %), 2022-09-30 (8.6 %); EURUSD ok; EXY ok — 6 day(s) off > 0.5 %: 2019-08-09 (0.5 %), 2020-03-20 (0.5 %), 2022-09-09 (0.5 %), 2023-04-28 (0.5 %), 2023-05-05 (0.5 %), 2025-04-22 (0.6 %); USDCHF ok; SXY ok — 5 day(s) off > 0.5 %: 2022-07-22 (0.8 %), 2024-11-05 (0.5 %), 2025-04-22 (0.6 %), 2026-03-13 (0.5 %), 2026-06-17 (0.8 %); USDSEK ok; USDDKK ok; USDNOK ok; USDPLN ok; AUDUSD ok; AXY ok — 2 day(s) off > 0.5 %: 2020-03-12 (0.9 %), 2020-04-16 (0.5 %); USDCNY ok; USDCNH CHECK — 68 day(s) off > 0.5 %: 2019-08-01 (0.8 %), 2019-08-05 (0.8 %), 2019-08-07 (0.8 %), 2019-08-08 (0.5 %), 2019-08-12 (0.6 %), 2019-10-04 (0.6 %).
