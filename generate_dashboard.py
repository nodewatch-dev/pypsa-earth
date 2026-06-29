import pypsa
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import base64
from io import BytesIO

print("Loading network...")
n = pypsa.Network('results/networks/elec_s_50_ec_lcopt_3h.nc')

# Set carrier colors
colors = {
    'solar': '#f59e0b', 'onwind': '#3b82f6', 'offwind-ac': '#06b6d4',
    'offwind-dc': '#0891b2', 'CCGT': '#ef4444', 'coal': '#6b7280',
    'oil': '#78716c', 'nuclear': '#a855f7', 'hydro': '#0ea5e9',
    'ror': '#38bdf8', 'geothermal': '#10b981', 'battery': '#8b5cf6',
    'H2': '#14b8a6', 'load shedding': '#dc2626', 'OCGT': '#fb923c',
}

# --- Statistics ---
print("Computing statistics...")

def flatten_and_agg(s):
    if isinstance(s.index, pd.MultiIndex):
        s = s.droplevel(0)
    return s.groupby(level=0).sum()

installed = flatten_and_agg(n.statistics.installed_capacity(groupby='carrier', nice_names=False)) / 1e3
optimal = flatten_and_agg(n.statistics.optimal_capacity(groupby='carrier', nice_names=False)) / 1e3
expanded = flatten_and_agg(n.statistics.expanded_capacity(groupby='carrier', nice_names=False)) / 1e3
supply = flatten_and_agg(n.statistics.supply(groupby='carrier', nice_names=False)) / 1e6
cf = flatten_and_agg(n.statistics.capacity_factor(groupby='carrier', nice_names=False))

exclude = ['load shedding', 'AC', 'battery charger', 'battery discharger', 'H2 electrolysis', 'H2 fuel cell']
installed = installed.drop(exclude, errors='ignore')
optimal = optimal.drop(exclude, errors='ignore')
expanded = expanded.drop(exclude, errors='ignore')
supply = supply.drop(exclude, errors='ignore')
cf = cf.drop(exclude, errors='ignore')

# --- CORRECT emissions ---
print("Computing emissions (correct: p * co2/eff)...")
weights = n.snapshot_weightings['generators']
gen_p = n.generators_t.p
gens = n.generators
co2_carriers = n.carriers[n.carriers['co2_emissions'] > 0]

emissions_by_carrier = {}
total_emissions = 0
for carrier_name in co2_carriers.index:
    carrier_gens = gens[gens.carrier == carrier_name]
    idx = carrier_gens.index.intersection(gen_p.columns)
    if len(idx) == 0:
        continue
    co2_intensity = co2_carriers.loc[carrier_name, 'co2_emissions']
    em = 0
    for g in idx:
        eff = carrier_gens.loc[g, 'efficiency']
        energy_el = (gen_p[g] * weights).sum()
        em += energy_el * co2_intensity / eff
    if em > 0.01e6:
        emissions_by_carrier[carrier_name] = em / 1e6
    total_emissions += em

total_emissions_mt = total_emissions / 1e6

# --- KPIs ---
total_demand_twh = n.loads_t.p.multiply(weights, axis=0).sum().sum() / 1e6
objective_bn = float(n.objective) / 1e9
expanded_gw = expanded.sum()

# --- Availability check ---
print("Checking p_max_pu values...")
conv_carriers = ['coal', 'CCGT', 'OCGT', 'oil', 'geothermal']
avail_info = {}
for c in conv_carriers:
    mask = gens.carrier == c
    if mask.any():
        avail_info[c] = gens.loc[mask, 'p_max_pu'].mean()

# --- Plotting ---
plt.rcParams.update({
    'figure.facecolor': '#1a1a2e', 'axes.facecolor': '#16213e',
    'axes.edgecolor': '#4a4a6a', 'axes.labelcolor': '#e0e0e0',
    'text.color': '#e0e0e0', 'xtick.color': '#b0b0b0',
    'ytick.color': '#b0b0b0', 'grid.color': '#2a2a4a', 'grid.alpha': 0.5,
})

def fig_to_base64(fig):
    buf = BytesIO()
    fig.savefig(buf, format='png', dpi=130, bbox_inches='tight', facecolor='#1a1a2e')
    buf.seek(0)
    b64 = base64.b64encode(buf.read()).decode('utf-8')
    plt.close(fig)
    return b64

def make_bar(data, title, ylabel):
    data = data[data > 0.001].sort_values(ascending=False)
    fig, ax = plt.subplots(figsize=(10, 3.5))
    bar_colors = [colors.get(c, '#71767b') for c in data.index]
    bars = ax.bar(range(len(data)), data.values, color=bar_colors, width=0.7)
    ax.set_xticks(range(len(data)))
    ax.set_xticklabels(data.index, rotation=35, ha='right', fontsize=9)
    ax.set_ylabel(ylabel, fontsize=10)
    ax.set_title(title, fontsize=13, fontweight='bold', pad=10)
    ax.grid(True, axis='y', alpha=0.3)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    for bar, val in zip(bars, data.values):
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + data.max()*0.02,
                f'{val:.1f}', ha='center', va='bottom', fontsize=8, color='#b0b0b0')
    fig.tight_layout()
    return fig_to_base64(fig)

def make_comparison(inst_data, opt_data, title):
    carriers = opt_data[opt_data > 0.01].sort_values(ascending=False).index
    inst = inst_data.reindex(carriers, fill_value=0)
    opt = opt_data.reindex(carriers, fill_value=0)
    fig, ax = plt.subplots(figsize=(10, 4))
    x = np.arange(len(carriers))
    w = 0.35
    ax.bar(x - w/2, inst.values, w, label='Existing', color='#4a5568')
    ax.bar(x + w/2, opt.values, w, label='Optimal', color='#3b82f6')
    ax.set_xticks(x)
    ax.set_xticklabels(carriers, rotation=35, ha='right', fontsize=9)
    ax.set_ylabel('GW', fontsize=10)
    ax.set_title(title, fontsize=13, fontweight='bold', pad=10)
    ax.legend(loc='upper right', framealpha=0.5, facecolor='#16213e', edgecolor='#4a4a6a')
    ax.grid(True, axis='y', alpha=0.3)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    fig.tight_layout()
    return fig_to_base64(fig)

def make_emissions_bar(em_dict, title):
    data = pd.Series(em_dict).sort_values(ascending=False)
    fig, ax = plt.subplots(figsize=(8, 3))
    bar_colors = [colors.get(c, '#71767b') for c in data.index]
    bars = ax.bar(range(len(data)), data.values, color=bar_colors, width=0.6)
    ax.set_xticks(range(len(data)))
    ax.set_xticklabels(data.index, rotation=35, ha='right', fontsize=9)
    ax.set_ylabel('Mt CO2', fontsize=10)
    ax.set_title(title, fontsize=13, fontweight='bold', pad=10)
    ax.grid(True, axis='y', alpha=0.3)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    for bar, val in zip(bars, data.values):
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + data.max()*0.02,
                f'{val:.1f}', ha='center', va='bottom', fontsize=8, color='#b0b0b0')
    fig.tight_layout()
    return fig_to_base64(fig)

print("Generating charts...")
img_comparison = make_comparison(installed, optimal, 'Existing vs Optimal Capacity')
img_expanded = make_bar(expanded, 'New Build (Expanded Capacity)', 'GW')
img_supply = make_bar(supply, 'Energy Supply', 'TWh')
img_cf = make_bar(cf[cf > 0.01] * 100, 'Capacity Factors', '%')
img_emissions = make_emissions_bar(emissions_by_carrier, 'CO2 Emissions by Source (correct: p/eff)')

# --- Map ---
print("Generating map...")
explore_map = n.explore(tiles='cartodbdark_matter')
explore_map.save('results/map_explore.html')

# --- Availability table HTML ---
avail_html = ''.join(f'<tr><td>{c}</td><td class="num">{v:.2f}</td></tr>' for c, v in avail_info.items())

# --- Build HTML ---
print("Assembling dashboard...")
html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>PyPSA-Earth Mexico Results</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #0f0f23; color: #e0e0e0; line-height: 1.5; }}
        .header {{ background: #1a1a2e; border-bottom: 1px solid #2a2a4a; padding: 1.5rem 2rem; }}
        .header h1 {{ font-size: 1.4rem; color: #fff; }}
        .header .sub {{ color: #8888aa; font-size: 0.85rem; margin-top: 0.3rem; }}
        .kpi-bar {{ display: flex; background: #16213e; border-bottom: 1px solid #2a2a4a; }}
        .kpi {{ flex: 1; padding: 1.2rem; text-align: center; border-right: 1px solid #2a2a4a; }}
        .kpi:last-child {{ border-right: none; }}
        .kpi .value {{ font-size: 1.6rem; font-weight: 700; }}
        .kpi .label {{ font-size: 0.7rem; color: #8888aa; text-transform: uppercase; margin-top: 0.2rem; }}
        .section {{ padding: 2rem; border-bottom: 1px solid #2a2a4a; }}
        .section h2 {{ font-size: 1rem; color: #8888aa; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 1.2rem; padding-bottom: 0.5rem; border-bottom: 1px solid #2a2a4a; }}
        .chart-img {{ width: 100%; max-width: 1000px; display: block; border-radius: 8px; }}
        .map-frame {{ width: 100%; height: 550px; border: 1px solid #2a2a4a; border-radius: 8px; }}
        .note {{ font-size: 0.8rem; color: #6666aa; margin-top: 0.5rem; }}
        .warn {{ font-size: 0.8rem; color: #f97316; margin-top: 0.5rem; }}
        table {{ border-collapse: collapse; font-size: 0.85rem; margin-top: 0.5rem; }}
        th, td {{ padding: 0.4rem 0.8rem; border-bottom: 1px solid #2a2a4a; }}
        th {{ color: #8888aa; text-align: left; }}
        td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
        .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 2rem; align-items: start; }}
        @media (max-width: 800px) {{ .grid-2 {{ grid-template-columns: 1fr; }} }}
    </style>
</head>
<body>
    <div class="header">
        <h1>Mexico Electricity System &mdash; 2030 Least-Cost Optimization</h1>
        <div class="sub">PyPSA-Earth &bull; 50 clusters &bull; 3h resolution &bull; Full year &bull; p_nom_max=2&times;IRENA &bull; Forced outage rates applied</div>
    </div>

    <div class="kpi-bar">
        <div class="kpi"><div class="value" style="color:#60a5fa">{total_demand_twh:.1f}</div><div class="label">Demand (TWh)</div></div>
        <div class="kpi"><div class="value" style="color:#f97316">{total_emissions_mt:.1f}</div><div class="label">CO&#8322; Emissions (Mt)</div></div>
        <div class="kpi"><div class="value" style="color:#10b981">{objective_bn:.1f}</div><div class="label">System Cost (bn &euro;)</div></div>
        <div class="kpi"><div class="value" style="color:#a855f7">{expanded_gw:.1f}</div><div class="label">New Build (GW)</div></div>
    </div>

    <div class="section">
        <h2>Interactive Network Map</h2>
        <iframe class="map-frame" src="map_explore.html"></iframe>
    </div>

    <div class="section">
        <h2>Existing vs Optimal Capacity</h2>
        <img class="chart-img" src="data:image/png;base64,{img_comparison}" alt="Existing vs Optimal">
    </div>

    <div class="section">
        <h2>New Build (Expanded Capacity)</h2>
        <img class="chart-img" src="data:image/png;base64,{img_expanded}" alt="Expanded">
    </div>

    <div class="section">
        <h2>Energy Supply by Technology</h2>
        <img class="chart-img" src="data:image/png;base64,{img_supply}" alt="Supply">
    </div>

    <div class="section">
        <div class="grid-2">
            <div>
                <h2>CO&#8322; Emissions (correct: p &times; EF / efficiency)</h2>
                <img class="chart-img" src="data:image/png;base64,{img_emissions}" alt="Emissions">
                <p class="warn">Total: {total_emissions_mt:.1f} Mt CO&#8322;. Uses PyPSA's internal formula: p &times; co2_emissions / efficiency.</p>
            </div>
            <div>
                <h2>Availability Factors Applied</h2>
                <table>
                    <tr><th>Technology</th><th>p_max_pu</th></tr>
                    {avail_html}
                </table>
                <p class="note">Source: CENACE/SEN forced outage rates (avg 2024-2025)</p>
            </div>
        </div>
    </div>

    <div class="section">
        <h2>Capacity Factors</h2>
        <img class="chart-img" src="data:image/png;base64,{img_cf}" alt="CF">
        <p class="note">Now bounded by availability: coal &le;71%, CCGT &le;84%, etc.</p>
    </div>
</body>
</html>
"""

with open('results/dashboard.html', 'w', encoding='utf-8') as f:
    f.write(html)

print(f"\\nDone! results/dashboard.html ({len(html)/1024:.0f} KB)")
print(f"\\nKPIs:")
print(f"  Demand:    {total_demand_twh:.1f} TWh")
print(f"  Emissions: {total_emissions_mt:.1f} Mt CO2 (CORRECT)")
print(f"  Cost:      {objective_bn:.1f} bn EUR")
print(f"  New build: {expanded_gw:.1f} GW")
print(f"\\nAvailability applied: {avail_info}")
print(f"\\nCapacity factors:")
for c, v in cf[cf > 0.01].sort_values(ascending=False).items():
    print(f"  {c}: {v*100:.1f}%")
