# Assumption log

Source types: **S** published source, **D** derived from observed data, **J** judgement of this study.

## Prices and costs

| Item | Value | Type | Source or reason |
|---|---|---|---|
| Gas 2030 | 33.2 EUR/MWh_th (EUR2024) | S | ERAA 2025 Annex 1, Table 8 (9.23 EUR/GJ) |
| Coal 2030 | 14.8 EUR/MWh_th | S | same (4.10 EUR/GJ) |
| CO2 2030 | 97.47 EUR/t | S | same |
| Hydrogen 2030 | 57.0 EUR/MWh_th | S | same (15.82 EUR/GJ) |
| Monthly fuel and CO2 prices 2023-2025 | TTF, South African coal, EEX auctions | S | World Bank Pink Sheet, ECB, EEX |
| Nuclear fuel, lignite, oil | 2.2; 8.6 (CZ 6.7); 55 EUR/MWh_th | S, J | lignite from ERAA groups; nuclear and oil rounded |
| Efficiency tranches | gas 57/49/37%, coal 42/36%, lignite 40/35% | J | within the ERAA standard efficiency ranges |
| Renewable bids | solar -5, onshore -8, offshore -10 EUR/MWh | J | set the level of negative prices |
| Value of lost load; surplus price | 3000; -100 EUR/MWh | J | |
| Demand-side response price | 500 EUR/MWh | J | |
| Electrolyser willingness to pay | hydrogen price x 0.68 | J | |
| Power-to-heat willingness to pay | (gas + 0.2052 x CO2) / 0.9 | J | replaces a gas boiler |

## Supply

| Item | Value | Type | Source or reason |
|---|---|---|---|
| 2030 capacities | `data/assumptions/eraa2025_capacity_2030_MW.csv` | S | ERAA 2025 final, National Estimates, on-market (solar: all) |
| Thermal maintenance 2030 | monthly means | S | ERAA 2025 maintenance profile |
| Forced outage rates 2030 | gas 6.2, coal 8.7, lignite 7.3, nuclear 4.7, oil 7.1, hydrogen 6.2% | S | ERAA 2025 Annex 1, Table 5 (oil: other non-renewable) |
| Back-test thermal capacity | 1.08 x highest output 2023-2025, at most installed | D | capacity seen in the market |
| Back-test availability | 80% | D | calibrated on 2023; scenario `availability_hist` applies it to 2030 |
| Must-run floor | monthly 15% quantile of 2023 output | D | calibrated on 2023 |
| Biomass, waste, other | mean observed output of the month | D | ERAA lists 12.8 GW German biomass and waste with a fixed profile that is not used here |
| Full-load hours 2030 | table `FLH` in `future.py` (DE solar 950, onshore 2000, offshore 3300) | J | scenario `flh_low` tests -10% |
| Hourly renewable profiles | observed 2023, 2024, 2025, trend removed | D | already include curtailment of those years |
| Reservoir hydro | monthly energy of the weather year, power x 0.6 | D | factor calibrated on 2023 |

## Demand, storage and grid

| Item | Value | Type | Source or reason |
|---|---|---|---|
| Annual demand 2030 | DE 604 TWh; others in `eraa2025_demand_2030.csv` | S | ERAA 2025 |
| Hourly demand shape | observed load of the weather year, scaled | J | no change of shape from heat pumps or vehicles |
| Exchange with countries outside the nine zones | as observed in the weather year | J | |
| Batteries | ERAA power and energy, duration at most 8 h, 94% each way | S, J | |
| Home batteries reacting to the market | 50% | J | `flex_low` 0%, `flex_high` 100% |
| Shiftable EV and heat pump load (iDSR) | ERAA power (DE 9.0 GW), 4 h, 99% each way | S, J | ERAA lists CH at 9.2 GW, taken as published |
| Pumped storage | 76% round trip, 7 h (AT, CH 100 h) | J | |
| Interconnection 2030 | ERAA net transfer capacities | S | `grid_low` -30% |
| Interconnection back-test | 0.6 x 99th percentile of physical flow | D | factor calibrated on 2023 |

## Scenarios

One change against central: gas 22 or 55; CO2 70 or 140; delayed renewables (DE solar 175, onshore 85, offshore 20 GW;
neighbours x0.85, offshore x0.8); demand -10% or +8%; thermal availability 80%; batteries x0.4, home 0%, flexible load
x0.3 (less flexibility) or x1.5, 100%, x1.3 (more); interconnection -30%; no German coal and lignite; wind and solar
full-load hours -10%.
