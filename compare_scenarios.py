import pypsa
import pandas as pd
import numpy as np

scenarios = [
    ('results/networks/elec_s_50_ec_lcopt_3h.nc', 'Least Cost'),
    ('results/networks/elec_s_50_ec_lcopt_Co2L0.8-3h.nc', 'CO2L 0.8 (128Mt)'),
    ('results/networks/elec_s_50_ec_lcopt_Co2L-3h.nc', 'CO2L 1.0 (160Mt)'),
    ('results/networks/elec_s_50_ec_lcopt_Co2L0.5-3h.nc', 'CO2L 0.5 (80Mt)'),
]

def flatten_and_agg(s):
    if isinstance(s.index, pd.MultiIndex):
        s = s.droplevel(0)
    return s.groupby(level=0).sum()

def compute_emissions(n):
    weights = n.snapshot_weightings['generators']
    gen_p = n.generators_t.p
    gens = n.generators
    co2_carriers = n.carriers[n.carriers['co2_emissions'] > 0]
    total = 0
    by_carrier = {}
    for carrier_name in co2_carriers.index:
        carrier_gens = gens[gens.carrier == carrier_name]
        idx = carrier_gens.index.intersection(gen_p.columns)
        if len(idx) == 0:
            continue
        co2_int = co2_carriers.loc[carrier_name, 'co2_emissions']
        em = 0
        for g in idx:
            eff = carrier_gens.loc[g, 'efficiency']
            energy = (gen_p[g] * weights).sum()
            em += energy * co2_int / eff
        if em > 0.01e6:
            by_carrier[carrier_name] = em / 1e6
        total += em
    return total / 1e6, by_carrier

print("=" * 80)
print("SCENARIO COMPARISON — 50 clusters, p_max_pu applied, NO renewable cap (p_nom_max removed)")
print("=" * 80)

results = []
for path, label in scenarios:
    print(f"\nLoading {label}...")
    n = pypsa.Network(path)
    
    exclude = ['load shedding', 'AC', 'battery charger', 'battery discharger', 'H2 electrolysis', 'H2 fuel cell']
    
    installed = flatten_and_agg(n.statistics.installed_capacity(groupby='carrier', nice_names=False)) / 1e3
    optimal = flatten_and_agg(n.statistics.optimal_capacity(groupby='carrier', nice_names=False)) / 1e3
    supply = flatten_and_agg(n.statistics.supply(groupby='carrier', nice_names=False)) / 1e6
    
    installed = installed.drop(exclude, errors='ignore')
    optimal = optimal.drop(exclude, errors='ignore')
    supply = supply.drop(exclude, errors='ignore')
    
    total_em, em_by_carrier = compute_emissions(n)
    demand_twh = n.loads_t.p.multiply(n.snapshot_weightings['generators'], axis=0).sum().sum() / 1e6
    cost_bn = float(n.objective) / 1e9
    
    results.append({
        'label': label,
        'demand_twh': demand_twh,
        'emissions_mt': total_em,
        'cost_bn': cost_bn,
        'installed': installed,
        'optimal': optimal,
        'supply': supply,
        'em_by_carrier': em_by_carrier,
    })

# --- Summary Table ---
print("\n" + "=" * 80)
print("SUMMARY")
print("=" * 80)
print(f"{'Scenario':<20} {'Demand TWh':>12} {'Emissions Mt':>14} {'Cost bn€':>12} {'RE share %':>12}")
print("-" * 72)
for r in results:
    re_carriers = ['solar', 'onwind', 'offwind-ac', 'offwind-dc', 'hydro', 'ror', 'geothermal']
    re_supply = r['supply'].reindex(re_carriers, fill_value=0).sum()
    total_supply = r['supply'][r['supply'] > 0].sum()
    re_share = re_supply / total_supply * 100 if total_supply > 0 else 0
    print(f"{r['label']:<20} {r['demand_twh']:>12.1f} {r['emissions_mt']:>14.1f} {r['cost_bn']:>12.1f} {re_share:>12.1f}")

# --- Capacity comparison ---
print("\n" + "=" * 80)
print("OPTIMAL CAPACITY (GW)")
print("=" * 80)
all_carriers = set()
for r in results:
    all_carriers.update(r['optimal'][r['optimal'] > 0.01].index)
all_carriers = sorted(all_carriers)

header = f"{'Technology':<15}" + "".join(f"{r['label']:>18}" for r in results)
print(header)
print("-" * len(header))
for c in all_carriers:
    row = f"{c:<15}"
    for r in results:
        val = r['optimal'].get(c, 0)
        row += f"{val:>18.1f}"
    print(row)
totals_row = f"{'TOTAL':<15}"
for r in results:
    totals_row += f"{r['optimal'][r['optimal']>0].sum():>18.1f}"
print("-" * len(header))
print(totals_row)

# --- Supply comparison ---
print("\n" + "=" * 80)
print("ENERGY SUPPLY (TWh)")
print("=" * 80)
supply_carriers = set()
for r in results:
    supply_carriers.update(r['supply'][r['supply'] > 0.1].index)
supply_carriers = sorted(supply_carriers)

header = f"{'Technology':<15}" + "".join(f"{r['label']:>18}" for r in results)
print(header)
print("-" * len(header))
for c in supply_carriers:
    row = f"{c:<15}"
    for r in results:
        val = r['supply'].get(c, 0)
        row += f"{val:>18.1f}"
    print(row)

# --- Emissions by source ---
print("\n" + "=" * 80)
print("EMISSIONS BY SOURCE (Mt CO2) — correct: p × EF / efficiency")
print("=" * 80)
em_carriers = set()
for r in results:
    em_carriers.update(r['em_by_carrier'].keys())
em_carriers = sorted(em_carriers)

header = f"{'Source':<15}" + "".join(f"{r['label']:>18}" for r in results)
print(header)
print("-" * len(header))
for c in em_carriers:
    row = f"{c:<15}"
    for r in results:
        val = r['em_by_carrier'].get(c, 0)
        row += f"{val:>18.1f}"
    print(row)
totals_row = f"{'TOTAL':<15}"
for r in results:
    totals_row += f"{r['emissions_mt']:>18.1f}"
print("-" * len(header))
print(totals_row)

# --- Existing vs new build ---
print("\n" + "=" * 80)
print("NEW BUILD = Optimal - Existing (GW)")
print("=" * 80)
header = f"{'Technology':<15}" + "".join(f"{r['label']:>18}" for r in results)
print(header)
print("-" * len(header))
for c in all_carriers:
    row = f"{c:<15}"
    for r in results:
        existing = r['installed'].get(c, 0)
        opt = r['optimal'].get(c, 0)
        diff = opt - existing
        if abs(diff) > 0.01:
            row += f"{diff:>18.1f}"
        else:
            row += f"{'—':>18}"
    print(row)
