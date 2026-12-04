# M-026 results tables (generated from artifacts/results.json by code/m026_report.py)

## Decision (SPEC rule)

| item | value |
|---|---|
| move_status | FORECAST |
| move_shipped | S1 |
| s1_beats_all_iv_benchmarks | yes |
| champion_beats_B2_and_B3 | yes |
| crush_status | DESCRIPTIVE |
| crush_shipped | K1 |
| ko_beats_all_crush_baselines | no |
| band_calibrated | yes |
| band_cover_headline | 0.502 |

Stage-A selection window 2021-01-01..2024-01-01 (n=20,872): mean pinball3 A1 1.5544, A3 1.5521 -> champion **A3**

## Registered comparisons (BH family, q=0.05)

| window | target | model | baseline | metric | n | weeks | loss model | loss base | rel. improvement [95% CI] | p | p (BH) | beats |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| headline_2024+ | y_move | A1 | B2 | MAE | 21,223 | 144 | 4.365 | 4.492 | +2.8% [+1.9%, +3.7%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | A1 | B2 | pinball | 21,223 | 144 | 1.896 | 1.972 | +3.9% [+3.1%, +4.7%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | A1 | B3 | MAE | 22,044 | 145 | 4.391 | 4.596 | +4.5% [+4.0%, +4.9%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | A1 | B3 | pinball | 22,044 | 145 | 1.908 | 2.016 | +5.4% [+4.9%, +5.8%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | A2 | B2 | MAE | 21,223 | 144 | 4.440 | 4.492 | +1.1% [+0.0%, +2.3%] | 0.0493 | 0.0512 | no |
| headline_2024+ | y_move | A2 | B3 | MAE | 22,044 | 145 | 4.465 | 4.596 | +2.9% [+2.5%, +3.3%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | A3 | B2 | MAE | 21,223 | 144 | 4.337 | 4.492 | +3.4% [+2.6%, +4.2%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | A3 | B2 | pinball | 21,223 | 144 | 1.884 | 1.972 | +4.5% [+3.8%, +5.2%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | A3 | B3 | MAE | 22,044 | 145 | 4.362 | 4.596 | +5.1% [+4.6%, +5.6%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | A3 | B3 | pinball | 22,044 | 145 | 1.896 | 2.016 | +6.0% [+5.4%, +6.6%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | S3 | B2 | MAE | 21,223 | 144 | 4.335 | 4.492 | +3.5% [+2.7%, +4.2%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | S3 | B2 | pinball | 21,223 | 144 | 1.882 | 1.972 | +4.6% [+3.9%, +5.3%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | S3 | B3 | MAE | 22,044 | 145 | 4.361 | 4.596 | +5.1% [+4.6%, +5.7%] | 0.0000 | 0.0000 | **yes** |
| headline_2024+ | y_move | S3 | B3 | pinball | 22,044 | 145 | 1.894 | 2.016 | +6.1% [+5.5%, +6.7%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A1 | B1 | MAE | 3,914 | 90 | 3.596 | 4.347 | +17.3% [+15.3%, +19.2%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A1 | B1 | pinball | 3,914 | 90 | 1.563 | 2.101 | +25.6% [+23.8%, +27.6%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A1 | B1k | MAE | 3,914 | 90 | 3.596 | 3.716 | +3.2% [+2.0%, +4.8%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A1 | B1k | pinball | 3,914 | 90 | 1.563 | 1.610 | +2.9% [+1.7%, +4.5%] | 0.0001 | 0.0001 | **yes** |
| iv_era_2025+ | y_move | A1 | B1x | MAE | 3,914 | 90 | 3.596 | 3.940 | +8.7% [+6.1%, +11.6%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A1 | B1x | pinball | 3,914 | 90 | 1.563 | 1.647 | +5.1% [+3.4%, +7.1%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A2 | B1 | MAE | 3,914 | 90 | 3.638 | 4.347 | +16.3% [+14.6%, +18.1%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A2 | B1k | MAE | 3,914 | 90 | 3.638 | 3.716 | +2.1% [+0.6%, +3.7%] | 0.0071 | 0.0075 | **yes** |
| iv_era_2025+ | y_move | A2 | B1x | MAE | 3,914 | 90 | 3.638 | 3.940 | +7.7% [+4.8%, +10.6%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A3 | B1 | MAE | 3,914 | 90 | 3.575 | 4.347 | +17.8% [+15.6%, +20.2%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A3 | B1 | pinball | 3,914 | 90 | 1.555 | 2.101 | +26.0% [+24.0%, +28.1%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A3 | B1k | MAE | 3,914 | 90 | 3.575 | 3.716 | +3.8% [+2.5%, +5.4%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A3 | B1k | pinball | 3,914 | 90 | 1.555 | 1.610 | +3.4% [+2.2%, +4.9%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A3 | B1x | MAE | 3,914 | 90 | 3.575 | 3.940 | +9.3% [+6.9%, +11.8%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | A3 | B1x | pinball | 3,914 | 90 | 1.555 | 1.647 | +5.6% [+4.0%, +7.3%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S1 | B1 | MAE | 3,914 | 90 | 3.604 | 4.347 | +17.1% [+14.7%, +19.7%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S1 | B1 | pinball | 3,914 | 90 | 1.555 | 2.101 | +26.0% [+23.8%, +28.4%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S1 | B1k | MAE | 3,914 | 90 | 3.604 | 3.716 | +3.0% [+1.9%, +4.4%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S1 | B1k | pinball | 3,914 | 90 | 1.555 | 1.610 | +3.4% [+2.4%, +4.5%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S1 | B1x | MAE | 3,914 | 90 | 3.604 | 3.940 | +8.5% [+6.4%, +10.8%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S1 | B1x | pinball | 3,914 | 90 | 1.555 | 1.647 | +5.6% [+3.8%, +7.4%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S3 | B1 | MAE | 3,914 | 90 | 3.560 | 4.347 | +18.1% [+15.6%, +20.8%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S3 | B1 | pinball | 3,914 | 90 | 1.543 | 2.101 | +26.6% [+24.2%, +29.0%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S3 | B1k | MAE | 3,914 | 90 | 3.560 | 3.716 | +4.2% [+2.8%, +5.8%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S3 | B1k | pinball | 3,914 | 90 | 1.543 | 1.610 | +4.2% [+3.0%, +5.6%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S3 | B1x | MAE | 3,914 | 90 | 3.560 | 3.940 | +9.7% [+7.6%, +11.8%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_move | S3 | B1x | pinball | 3,914 | 90 | 1.543 | 1.647 | +6.3% [+4.8%, +7.9%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_crush | KO | K0 | MAE | 3,914 | 90 | 0.075 | 0.090 | +16.3% [+11.9%, +20.4%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_crush | KO | K0 | pinball | 3,914 | 90 | 0.033 | 0.040 | +15.7% [+11.9%, +19.2%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_crush | KO | K1 | MAE | 3,914 | 90 | 0.075 | 0.078 | +3.8% [-0.9%, +7.9%] | 0.0980 | 0.0980 | no |
| iv_era_2025+ | y_crush | KO | K1 | pinball | 3,914 | 90 | 0.033 | 0.035 | +4.3% [-0.4%, +8.5%] | 0.0650 | 0.0663 | no |
| iv_era_2025+ | y_crush | KO | K2 | MAE | 3,914 | 90 | 0.075 | 0.106 | +29.1% [+23.2%, +35.2%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_crush | KO | K2 | pinball | 3,914 | 90 | 0.033 | 0.047 | +29.6% [+24.2%, +35.3%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_crush | KG | K0 | MAE | 3,914 | 90 | 0.065 | 0.090 | +27.9% [+24.4%, +31.4%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_crush | KG | K0 | pinball | 3,914 | 90 | 0.029 | 0.040 | +27.2% [+24.0%, +30.4%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_crush | KG | K1 | MAE | 3,914 | 90 | 0.065 | 0.078 | +17.1% [+13.1%, +20.8%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_crush | KG | K1 | pinball | 3,914 | 90 | 0.029 | 0.035 | +17.3% [+13.4%, +20.9%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_crush | KG | K2 | MAE | 3,914 | 90 | 0.065 | 0.106 | +39.0% [+33.1%, +44.7%] | 0.0000 | 0.0000 | **yes** |
| iv_era_2025+ | y_crush | KG | K2 | pinball | 3,914 | 90 | 0.029 | 0.047 | +39.1% [+33.8%, +44.6%] | 0.0000 | 0.0000 | **yes** |

## Unregistered sensitivities (not in the BH family)

| window | model | baseline | metric | n | loss model | loss base | rel [95% CI] | p |
|---|---|---|---|---|---|---|---|---|
| iv_era_2025+ (post-freeze B1xk) | S1 | B1xk | MAE | 3,914 | 3.604 | 3.761 | +4.2% [+2.1%, +6.4%] | 0.0003 |
| iv_era_2025+ (post-freeze B1xk) | S1 | B1xk | pinball | 3,914 | 1.555 | 1.647 | +5.5% [+3.6%, +7.5%] | 0.0000 |
| iv_era_2025+ (post-freeze B1xk) | A3 | B1xk | MAE | 3,914 | 3.575 | 3.761 | +5.0% [+3.1%, +6.9%] | 0.0000 |
| iv_era_2025+ (post-freeze B1xk) | A3 | B1xk | pinball | 3,914 | 1.555 | 1.647 | +5.5% [+3.9%, +7.3%] | 0.0000 |
| selection_2021-2023 | A3 | B2 | MAE | 19,808 | 3.494 | 3.652 | +4.3% [+3.5%, +5.2%] | 0.0000 |
| selection_2021-2023 | A3 | B2 | pinball | 19,808 | 1.518 | 1.604 | +5.4% [+4.7%, +6.1%] | 0.0000 |
| selection_2021-2023 | A3 | B3 | MAE | 20,872 | 3.571 | 3.712 | +3.8% [+3.3%, +4.4%] | 0.0000 |
| selection_2021-2023 | A3 | B3 | pinball | 20,872 | 1.552 | 1.630 | +4.8% [+4.3%, +5.4%] | 0.0000 |

## IV era 2025+: every forecast on one common sample (n=3,833)

| forecast | MAE (pp) | pinball3 | cover [q25,q75] |
|---|---|---|---|
| B1 | 4.323 | 2.090 | 0.226 |
| B1k | 3.685 | 1.594 | 0.520 |
| B1x | 3.900 | 1.632 | 0.463 |
| B1xk | 3.730 | 1.632 | 0.469 |
| B2 | 3.724 | 1.638 | 0.384 |
| B3 | 3.745 | 1.639 | 0.456 |
| S1 | 3.578 | 1.543 | 0.500 |
| S3 | 3.540 | 1.533 | 0.494 |
| A3 | 3.553 | 1.545 | 0.479 |
| A2 | 3.621 | — | — |

## Per year (rows where the champion, B2 and B3 all exist)

| year | n | MAE_A3 | MAE_B2 | MAE_B3 | MAE_A1 | MAE_A2 | pinball3_A3 | pinball3_B2 | pinball3_B3 | cover_champion |
|---|---|---|---|---|---|---|---|---|---|---|
| 2021 | 6,317 | 2.937 | 3.138 | 3.054 | 2.957 | 2.929 | 1.275 | 1.376 | 1.334 | 0.482 |
| 2022 | 6,643 | 3.684 | 3.855 | 3.827 | 3.677 | 3.754 | 1.608 | 1.703 | 1.685 | 0.463 |
| 2023 | 6,848 | 3.822 | 3.930 | 3.946 | 3.814 | 3.945 | 1.654 | 1.717 | 1.730 | 0.468 |
| 2024 | 7,237 | 4.264 | 4.343 | 4.517 | 4.304 | 4.412 | 1.853 | 1.905 | 1.980 | 0.457 |
| 2025 | 7,699 | 4.405 | 4.568 | 4.661 | 4.441 | 4.516 | 1.911 | 2.003 | 2.043 | 0.473 |
| 2026 | 6,287 | 4.339 | 4.569 | 4.519 | 4.341 | 4.378 | 1.887 | 2.011 | 1.984 | 0.489 |

## Band calibration: headline_by_year

| forecast | n | cover [q25,q75] (target 0.50) | share above q50 (target 0.50) | mean y / mean q50 | by year: cover |
|---|---|---|---|---|---|
| A3 | 22,044 | 0.473 | 0.531 | 1.383 | 2024: 0.46 (n=7,457); 2025: 0.47 (n=7,983); 2026: 0.49 (n=6,604) |
| A1 | 22,044 | 0.473 | 0.538 | 1.425 | 2024: 0.46 (n=7,457); 2025: 0.48 (n=7,983); 2026: 0.49 (n=6,604) |
| S3 | 22,044 | 0.476 | 0.525 | 1.364 | 2024: 0.46 (n=7,457); 2025: 0.48 (n=7,983); 2026: 0.50 (n=6,604) |
| B2 | 21,223 | 0.388 | 0.510 | 1.215 | 2024: 0.39 (n=7,237); 2025: 0.38 (n=7,699); 2026: 0.40 (n=6,287) |
| B3 | 22,044 | 0.458 | 0.571 | 1.661 | 2024: 0.44 (n=7,457); 2025: 0.46 (n=7,983); 2026: 0.47 (n=6,604) |

## Band calibration: iv_era

| forecast | n | cover [q25,q75] (target 0.50) | share above q50 (target 0.50) | mean y / mean q50 | by year: cover |
|---|---|---|---|---|---|
| S1 | 3,914 | 0.502 | 0.456 | 1.103 | 2025: 0.50 (n=2,197); 2026: 0.50 (n=1,717) |
| A3 | 14,587 | 0.482 | 0.516 | 1.339 | 2025: 0.47 (n=7,983); 2026: 0.49 (n=6,604) |
| B1 | 3,914 | 0.226 | 0.808 | 3.515 | 2025: 0.23 (n=2,197); 2026: 0.22 (n=1,717) |
| B1k | 3,914 | 0.522 | 0.465 | 1.140 | 2025: 0.51 (n=2,197); 2026: 0.54 (n=1,717) |
| B1x | 3,914 | 0.464 | 0.490 | 1.182 | 2025: 0.46 (n=2,197); 2026: 0.47 (n=1,717) |
| B1xk | 3,914 | 0.470 | 0.517 | 1.259 | 2025: 0.47 (n=2,197); 2026: 0.47 (n=1,717) |

## Band calibration: crush_iv_era

| forecast | n | cover [q25,q75] (target 0.50) | share above q50 (target 0.50) | mean y / mean q50 | by year: cover |
|---|---|---|---|---|---|
| KO | 3,914 | 0.522 | 0.533 | 1.009 |  |
| KG | 3,914 | 0.466 | 0.537 | 1.014 |  |
| K0 | 3,914 | 0.530 | 0.593 | 1.030 |  |
| K1 | 3,914 | 0.609 | 0.622 | 1.031 |  |
| K2 | 3,914 | 0.538 | 0.472 | 0.988 |  |

### headline_champion_by_pred_quintile

| group | n | cover | above q50 |
|---|---|---|---|
| 0 | 4,409 | 0.476 | 0.527 |
| 1 | 4,409 | 0.467 | 0.533 |
| 2 | 4,408 | 0.474 | 0.542 |
| 3 | 4,409 | 0.473 | 0.534 |
| 4 | 4,409 | 0.476 | 0.520 |

### headline_champion_by_sector

| group | n | cover | above q50 |
|---|---|---|---|
| Communication Services | 759 | 0.489 | 0.520 |
| Consumer Discretionary | 2,688 | 0.466 | 0.540 |
| Consumer Staples | 898 | 0.489 | 0.510 |
| Energy | 1,077 | 0.501 | 0.542 |
| Financials | 3,631 | 0.490 | 0.500 |
| Health Care | 3,376 | 0.467 | 0.526 |
| Industrials | 2,931 | 0.449 | 0.558 |
| Information Technology | 3,492 | 0.465 | 0.554 |
| Materials | 1,127 | 0.480 | 0.535 |
| Real Estate | 1,482 | 0.491 | 0.519 |
| Utilities | 583 | 0.449 | 0.504 |

### headline_champion_by_session

| group | n | cover | above q50 |
|---|---|---|---|
| after_close | 12,234 | 0.477 | 0.531 |
| before_open | 9,341 | 0.468 | 0.533 |
| during_market | 469 | 0.488 | 0.516 |

## Segments, headline window: champion MAE vs B2 / B3

| segment | group | n | MAE champion | rel vs B2 | rel vs B3 |
|---|---|---|---|---|---|
| size | ? | 413 | 6.555 | +1.4% | +6.7% |
| size | large | 6,319 | 3.358 | +3.4% | +5.6% |
| size | mega | 440 | 3.204 | +6.0% | +8.4% |
| size | mid | 8,091 | 4.227 | +3.9% | +4.9% |
| size | small | 5,960 | 5.456 | +3.0% | +4.7% |
| session | after_close | 11,777 | 4.609 | +3.3% | +6.1% |
| session | before_open | 8,985 | 4.063 | +3.7% | +3.4% |
| session | during_market | 461 | 2.737 | +2.4% | +7.7% |
| sector | Communication Services | 696 | 4.443 | +7.6% | +5.7% |
| sector | Consumer Discretionary | 2,627 | 4.879 | +4.2% | +4.8% |
| sector | Consumer Staples | 865 | 3.880 | +3.3% | +4.9% |
| sector | Energy | 1,019 | 2.849 | +2.8% | +2.7% |
| sector | Financials | 3,527 | 2.927 | +4.5% | +8.1% |
| sector | Health Care | 3,245 | 5.312 | +1.9% | +4.2% |
| sector | Industrials | 2,830 | 4.554 | +3.1% | +3.8% |
| sector | Information Technology | 3,319 | 6.202 | +3.0% | +5.4% |
| sector | Materials | 1,083 | 4.164 | +2.8% | +5.1% |
| sector | Real Estate | 1,441 | 2.212 | +5.2% | +4.5% |
| sector | Utilities | 571 | 2.024 | +6.9% | +7.9% |

## Decision-economics proxy: model / IV-excess implied (IV era 2025+)

| model | n | weeks | Spearman IC [95% CI] | mean (B1x - y) low / mid / high tercile | low - high [95% CI] |
|---|---|---|---|---|---|
| S1 | 3,907 | 90 | 0.341 [0.294, 0.391] | 1.66 / 0.33 / -1.99 | 3.64 [3.11, 4.18] |
| A3 | 3,907 | 90 | 0.336 [0.294, 0.376] | 1.77 / 0.11 / -1.88 | 3.65 [3.22, 4.14] |

## Crush (IV era 2025+): point MAE of the ratio

| forecast | n | MAE | median forecast | median actual |
|---|---|---|---|---|
| K0 | 3,914 | 0.0899 | 0.794 | 0.818 |
| K1 | 3,914 | 0.0783 | 0.794 | 0.818 |
| K2 | 3,914 | 0.1063 | 0.820 | 0.818 |
| KO | 3,914 | 0.0753 | 0.810 | 0.818 |
| KG | 3,914 | 0.0649 | 0.818 | 0.818 |

## Controls

| fold cutoff | n train | train pinball3 (A3) | test pinball3 (A3) |
|---|---|---|---|
| 2021-01-01 | 23,576 | 1.2883 | 1.3371 |
| 2024-01-01 | 44,449 | 1.3831 | 1.8918 |
| 2026-07-01 | 64,194 | 1.5045 | 1.7593 |

Label-shuffle control, 2024Q1 (n=1,814): A3 trained on shuffled labels pinball3 2.1513; B3 2.0341; real A3 1.8918

## Feature importance

| feature | OOS (fit < 2025-10-01, next 12m) | saved fit, last 12m (in-sample) |
|---|---|---|
| prev_med8 | 0.0648 ± 0.0038 | 0.0725 |
| sector | 0.0171 ± 0.0016 | 0.0263 |
| base_vol | 0.0122 ± 0.0007 | 0.0193 |
| log_mcap_pit | 0.0053 ± 0.0009 | 0.0127 |
| log_adv63 | 0.0028 ± 0.0004 | 0.0069 |
| prev_last | 0.0022 ± 0.0010 | 0.0061 |
| pre21 | 0.0013 ± 0.0004 | 0.0044 |
| prev_disp8 | 0.0012 ± 0.0004 | 0.0047 |
| prev_scaled8 | 0.0007 ± 0.0002 | 0.0033 |
| days_since_last | 0.0006 ± 0.0002 | 0.0040 |
| abs_pre21 | 0.0005 ± 0.0001 | 0.0022 |
| session | 0.0001 ± 0.0002 | 0.0016 |
| is_q4 | -0.0000 ± 0.0001 | 0.0002 |
| n_prev | -0.0001 ± 0.0001 | 0.0001 |
| mkt_rv21 | -0.0004 ± 0.0003 | 0.0023 |

### A1 OLS standardised coefficients (log |move|, full-sample fit)

| term | coef | coef x sd |
|---|---|---|
| prev_med8 | 0.3176 | 0.2245 |
| log_mcap_pit | -0.1090 | -0.1589 |
| base_vol | 0.2520 | 0.1260 |
| log_adv63 | 0.0711 | 0.1113 |
| sector_Real Estate | -0.4012 | -0.1044 |
| sector_Utilities | -0.4766 | -0.0805 |
| sector_Financials | -0.2163 | -0.0801 |
| sector_Energy | -0.2606 | -0.0549 |
| prev_last | 0.0382 | 0.0430 |
| prev_disp8 | 0.1330 | 0.0419 |
| sector_Information Technology | 0.1123 | 0.0399 |
| prev_scaled8_missing | 0.2407 | 0.0339 |
| prev_disp8_missing | -0.1309 | -0.0338 |
| prev_med8_missing | -0.3352 | -0.0318 |
| session_during_market | -0.1723 | -0.0310 |
| pre21 | -0.2046 | -0.0245 |
| n_prev_frac | -0.0861 | -0.0216 |
| days_since_last | 0.1217 | 0.0199 |
| log_mcap_pit_missing | 0.1309 | 0.0188 |
| abs_pre21 | 0.1987 | 0.0178 |

## Tuning (once; train < 2019-12-25, validate 2020-01-01..2021-01-01, n_train 17,666, n_val 5,911, 6 trials)

| # | config | val pinball3 |
|---|---|---|
| 0 | {'max_leaf_nodes': 15, 'min_samples_leaf': 200, 'max_iter': 300} | 1.5146 |
| 1 | {'max_leaf_nodes': 15, 'min_samples_leaf': 800, 'max_iter': 300} | 1.5023 |
| 2 | {'max_leaf_nodes': 31, 'min_samples_leaf': 200, 'max_iter': 300} | 1.5127 |
| 3 | {'max_leaf_nodes': 31, 'min_samples_leaf': 800, 'max_iter': 300} | 1.5038 |
| 4 | {'max_leaf_nodes': 15, 'min_samples_leaf': 400, 'max_iter': 600} | 1.5175 |
| 5 | {'max_leaf_nodes': 31, 'min_samples_leaf': 400, 'max_iter': 150} | 1.4942 |

chosen: {'max_leaf_nodes': 31, 'min_samples_leaf': 400, 'max_iter': 150}

## Provenance

- SPEC md5 frozen 4dcb97acc67b47159202c3cfc7c1ac8a / now 4dcb97acc67b47159202c3cfc7c1ac8a
- panel snapshot {"ledger_md5": "9b4621371eb95818fd00d51211f8309b", "ledger_rows": 154936, "bars_last_date": "2026-10-16", "iv_last_date": "2026-10-16", "universe_md5": "61f01d386d544419270538b2e5923c2d", "code_md5": "b60d1829fc971d24a65545e5fc9855a5"}
- final fit 2026-10-19T02:17:24Z, code md5 b60d1829fc971d24a65545e5fc9855a5, sklearn 1.6.1, seed 26, rows 66,493, IV rows 4,519, train through 2026-10-16
- runtime 438.6 s, BH family size 53
