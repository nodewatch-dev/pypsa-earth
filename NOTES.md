# PyPSA-Earth MX — Operational Notes

Local knowledge, workflows, and gotchas for running PyPSA-Earth scenarios
for Mexico. See `patches/README.md` for code-level modifications.

---

## Workflow

### Config management

Stored configs live in `configs/COUNTRY/SCENARIO.yaml`. The active config is
always `config.yaml` at root. To switch scenarios:

```bash
cp configs/MX/elec.yaml config.yaml
```

### Running the model

```bash
pixi run snakemake -j4 solve_all_networks
```

### Re-running after config changes

Don't delete files manually. Use `--forcerun` (`-R`) to re-run from a specific
rule and cascade downstream:

```bash
# After changing anything in add_electricity (availability, RE caps, etc.)
pixi run snakemake -j4 solve_all_networks -R add_electricity

# After changing only solver/optimization options
pixi run snakemake -j4 solve_all_networks -R prepare_network
```

---

## Analyzing Results

### Using `n.statistics` (recommended)

```python
import pypsa

n = pypsa.Network('results/networks/elec_s_50_ec_lcopt_3h.nc')

# Capacity comparison
n.statistics.installed_capacity(groupby='carrier')   # existing
n.statistics.optimal_capacity(groupby='carrier')     # after optimization
n.statistics.expanded_capacity(groupby='carrier')    # new build only

# Energy & dispatch
n.statistics.supply(groupby='carrier')               # energy generated (MWh)
n.statistics.curtailment(groupby='carrier')          # curtailed (MWh)
n.statistics.capacity_factor(groupby='carrier')      # utilization (0-1)

# Costs
n.statistics.capex(groupby='carrier')
n.statistics.opex(groupby='carrier')
n.statistics.expanded_capex(groupby='carrier')
```

### Groupby options

- `'carrier'` — by technology (most common)
- `'bus'` — by node/region
- `'country'` — by country
- `['carrier', 'bus']` — multi-index

### Units

- Energy from `n.statistics`: **MWh** → divide by `1e6` for TWh
- Capacity from `n.statistics`: **MW** → divide by `1e3` for GW
- `supply()` already accounts for snapshot weightings

### Reference

https://docs.pypsa.org/stable/user-guide/statistics/

---

## CO2 Emission Factors

### How PyPSA handles emissions (CRITICAL)

The `co2_emissions` on carriers is **tCO2 per MWh_thermal** (fuel burned).
PyPSA divides by efficiency internally:

```
actual_emissions = p_electric × co2_emissions / efficiency
```

Source: `pypsa/optimization/global_constraints.py` line ~284:
```python
em_pu = gens.carrier.map(emissions) / efficiency
```

### Common mistake

Computing `p × co2_emissions` without `/efficiency` **undercounts by ~2×**.

Correct post-processing:

```python
total_emissions = 0
for carrier_name in co2_carriers.index:
    carrier_gens = gens[gens.carrier == carrier_name]
    idx = carrier_gens.index.intersection(gen_p.columns)
    co2_intensity = co2_carriers.loc[carrier_name, 'co2_emissions']
    for g in idx:
        eff = carrier_gens.loc[g, 'efficiency']
        energy_el = (gen_p[g] * weights).sum()
        total_emissions += energy_el * co2_intensity / eff
```

### Effective emission factors vs IPCC

| Technology | co2_emissions (thermal) | Efficiency | Effective (gCO2/kWh_el) | IPCC 2014 |
|---|---|---|---|---|
| CCGT | 0.187 | 50.0% | **374** | 490 |
| OCGT | 0.187 | 39.0% | **479** | 490 |
| Coal | 0.354 | 46.4% | **763** | 820 |
| Lignite | 0.334 | 44.7% | **747** | — |
| Oil | 0.248 | 39.3% | **631** | 650 |
| Geothermal | 0.026 | 23.9% | **109** | 38* |

*IPCC geothermal is lifecycle; PyPSA is direct only.

PyPSA values are slightly below IPCC because the model uses **2030 projected
efficiencies** (new builds), not current fleet averages.

### Source

From `resources/costs_2030.csv` "CO2 intensity":
- gas: 0.198 tCO2/MWh_th (stoichiometric CH₄)
- coal: 0.336 tCO2/MWh_th (German UBA)
- oil: 0.257 tCO2/MWh_th (stoichiometric diesel)
- lignite: 0.407 tCO2/MWh_th (German UBA)

---

## Conventional Plant Availability Factors

### The problem

By default, `p_max_pu = 1.0` for all conventional generators (except nuclear
which uses IAEA data). Coal, gas, oil run at 100% availability — unrealistic.

### Where to configure

Top-level `conventional:` section in `config.yaml`:

```yaml
conventional:
  coal:
    p_max_pu: 0.71
  CCGT:
    p_max_pu: 0.84
  OCGT:
    p_max_pu: 0.78
  oil:
    p_max_pu: 0.64
  geothermal:
    p_max_pu: 0.76
```

Applied in `scripts/add_electricity.py` lines 808-825.

### Options

| Method | Config syntax | Effect |
|---|---|---|
| Scalar | `p_max_pu: 0.71` | Same for all plants of that carrier |
| Country CSV | `p_max_pu: data/coal_p_max_pu.csv` | Per-country (ISO codes as index) |

### Which outage rate?

- **Forced outage only** — optimizer already schedules economic downtime
  (implicitly covers maintenance windows)
- **Forced + maintenance** — more conservative if maintenance can't be flexibly
  scheduled

### Mexico values (CENACE/SEN, avg 2024-2025 forced outage rates)

| Technology | Forced Outage Rate | p_max_pu |
|---|---|---|
| Carbón (coal) | 0.29 | **0.71** |
| Ciclo Combinado (CCGT) | 0.16 | **0.84** |
| Turbogas (OCGT) | 0.22 | **0.78** |
| Térmica convencional (oil) | 0.36 | **0.64** |
| Geotérmica | 0.24 | **0.76** |

Source: Sistema Eléctrico Nacional, Reporte Mensual Enero 2026,
"Por concepto de Falla" table.

---

## Renewable Capacity Constraints

### `p_nom_max` multiplier (patched — see patches/README.md)

Caps maximum installable RE at N× IRENA current capacity:

```yaml
electricity:
  estimate_renewable_capacities:
    stats: "irena"
    year: 2023
    p_nom_min: 1
    p_nom_max: 2    # 2× current installed
    technology_mapping:
      Offshore: [offwind-ac, offwind-dc]
      Onshore: [onwind]
      PV: [solar]
```

For Mexico with `p_nom_max: 2`:
- Solar capped at ~35 GW (2× ~17 GW IRENA 2023)
- Onwind capped at ~22 GW (2× ~11 GW IRENA target)

---

## Mexico-Specific Data

### Hydro

Added to `data/hydro_capacities.csv`:
- Discharge: 12.8 GW
- Storage: 15 TWh
- Avg hourly inflow: 3.42 GWh

Config: `renewable.hydro.hydro_max_hours: "energy_capacity_totals_by_country"`

### CO2 base year

```yaml
electricity:
  co2base: 160e+6    # 160 Mt (Mexico ~1990 electricity emissions)
  automatic_emission: false
```

Do NOT use `automatic_emission: true` — the EDGAR data has a units issue
(returns kt but PyPSA interprets as tonnes, giving ~1000× too low values).
