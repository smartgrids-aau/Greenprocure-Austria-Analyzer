# Greenprocure-Austria-Analyzer

This repo contains the source code for the ABC/XYZ analysis of the CO2 equivalents (CO2e) of municipal procurement in two municipalities of the KEM Carnica Rosental, Austria (bookings 2018-2022). It accompanies the paper *Combining ABC and XYZ Analysis to Prioritise CO2 Reduction in Municipal Procurement: Concept and Initial Implementation in Two Austrian Municipalities* (reference to be added after publication).

The data is available in  a separate repository: [Greenprocure-Austria-Dataset](https://github.com/smartgrids-aau/Greenprocure-Austria-Dataset).

## Quick start

Requirements: Python 3, git and GNU make. Further python packages are documented in requirements.txt

```
pip install -r requirements.txt
make all
```

`make all` clones the dataset into `data/`, runs the tests and the three scenarios of the paper and writes the results to `Output/<scenario>/`. One scenario takes about 3 minutes; `make -j3 all` runs them in parallel.

| Target | What it does |
|---|---|
| `make data` | clone the dataset repository into `data/` |
| `make update-data` | pull the latest dataset |
| `make test` | check the ABC and XYZ rules |
| `make mid` | reference run: reference emission factors and prices per kilogram |
| `make low` / `make high` | lower / upper end of the emission factor ranges, combined with prices per kilogram 1.5 times higher / lower for masses derived from prices |
| `make all` | `test` and the three scenarios |
| `make clean` / `make distclean` | remove `Output/` / also the cloned dataset |

Options: `DATA_DIR=<folder>` uses your own copy of the dataset repository (the folder that contains `Dataset/`), `DATA_REPO=<url>` changes the clone source.

## What the analysis does

1. Reads the bookings of each municipality and splits them into fuels, consumables and durable goods. Fuels and the operating fluids of vehicles and machines (oils, antifreeze; list `OPERATING_FLUIDS` in `code/TablePreprocessor.py`) are not analysed. Bookings that list several goods in one line and bookings without a goods category with an emission factor are excluded; credit notes for goods are netted against purchases.
2. Determines the mass of each booking (`code/mass_assumptions.py`): a mass stated in the booking text is used; other mass estimates of the dataset are kept when the price per kilogram they imply lies within the plausible range of their category (`code/price_per_kg.csv`); all other bookings get the amount divided by a price per kilogram of the category (from bookings that state their quantity, from the category's own plausible bookings, or the median of confirmed shop products). The shop products behind the ranges, with URL, price, VAT, weight and date, are listed in `code/price_verification.csv`.
3. Multiplies the mass by the emission factor of the category (`code/CO2Data.xlsx`).
4. **ABC** by cumulative share of the CO2e and of the expenditure: a category gets the class in which its contribution starts (share before it below 50 %: A, below 80.9 %: B, otherwise C).
5. **XYZ** by the coefficient of variation of the yearly CO2e (years without purchases count as 0, sample standard deviation): X up to 0.5, Y up to 1.0, otherwise Z.
6. Writes classification tables (xlsx), `coverage.txt` (share of expenditure with a CO2 estimate) and the ABC/XYZ heatmaps.

## Emission factors (`code/CO2Data.xlsx`)

| Column | Meaning |
|---|---|
| `Material`, `Material_EN` | product group of the dataset and its English name |
| `gCO2Kg` | mid value, g CO2e per kg (cradle-to-gate) |
| `gCO2Kg_low`, `gCO2Kg_high` | range used by the scenarios `low` and `high`; equal to the mid value where no range was determined |
| `Source` | origin of the value, see below |

All values are computed with ecoinvent 3.8 (cut-off system model, IPCC 2013 GWP100, cradle-to-gate). Each row states the ecoinvent activities behind the value. For goods without a dataset (e.g. tyres, meters, lamps) the factor is built from components with assumed composition shares, so these factors are estimates of the order of magnitude. ecoinvent is licensed and not part of this repository, only the resulting numbers.

## Structure

```
Makefile         targets listed above
code/            pipeline (run.py, scenario.py, mass rule, ABC and XYZ analysis), CO2Data.xlsx,
                 price_per_kg.csv and price_verification.csv
tests/           checks of the classification rules
requirements.txt Python packages
data/            dataset repository, created by make data (not tracked)
Output/          results, created by make (not tracked)
```

## License

see LICENSE.txt
