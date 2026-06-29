# Local Patches to PyPSA-Earth

This folder documents local modifications to PyPSA-Earth scripts that fix bugs
or add missing features not yet available upstream.

---

## Patch 001: Enforce `p_nom_max` multiplier from config (2026-06-28)

**File:** `scripts/add_electricity.py` (around line 665)

**Problem:**
The config option `electricity.estimate_renewable_capacities.p_nom_max` is
documented as a multiplier that caps the maximum installable renewable capacity
at N× the IRENA installed capacity. However, the code never reads or applies
this value. Instead, `p_nom_max` for each generator is set purely from the
resource-potential dataset (`ds["p_nom_max"]`), which reflects the theoretical
land-area potential — typically thousands of GW for solar/wind in large
countries. This makes the config setting a no-op and allows unrealistically
large renewable build-out in optimization.

**Root cause:**
This feature exists in PyPSA-Eur but was not ported to PyPSA-Earth. The
`add_electricity.py` script reads IRENA data for gap-filling (`p_nom_min`) but
never uses the multiplier to cap `p_nom_max`.

**Fix applied:**
After the IRENA gap-filling block and before calling `n.madd("Generator", ...)`,
we added logic that:

1. Reads `estimate_cfg.get("p_nom_max")` — the multiplier from config.
2. If present and IRENA targets exist, computes the cap per country as
   `IRENA_capacity × multiplier`.
3. Distributes the cap evenly across buses in each country.
4. Clips the resource-potential `p_nom_max` to be no larger than this cap using
   `p_nom_max.clip(upper=cap_per_bus)`.
5. Logs the resulting total cap for each carrier.

**Code added (inserted at line 665):**

```python
# Cap p_nom_max using estimate_renewable_capacities.p_nom_max multiplier
p_nom_max_mult = estimate_cfg.get("p_nom_max")
if p_nom_max_mult and not targets.empty:
    buses_country = n.buses.loc[ds.indexes["bus"], "country"]
    cap_by_country = targets * p_nom_max_mult
    cap_per_bus = pd.Series(0.0, index=ds.indexes["bus"])
    for country, cap in cap_by_country.items():
        buses_c = buses_country[buses_country == country].index
        if len(buses_c) > 0:
            cap_per_bus.loc[buses_c] = cap / len(buses_c)

    p_nom_max = p_nom_max.clip(upper=cap_per_bus)
    logger.info(
        f"{carrier}: p_nom_max capped at {p_nom_max_mult}x IRENA = "
        f"{p_nom_max.sum()/1e3:.2f} GW total"
    )
```

**Config required:**
The `technology_mapping` key must be present under
`electricity.estimate_renewable_capacities` for IRENA targets to be resolved:

```yaml
electricity:
  estimate_renewable_capacities:
    stats: "irena"
    year: 2023
    p_nom_min: 1
    p_nom_max: 2          # ← multiplier: 2× current IRENA capacity
    technology_mapping:
      Offshore: [offwind-ac, offwind-dc]
      Onshore: [onwind]
      PV: [solar]
```

**Expected effect for Mexico (p_nom_max: 2):**
- Solar: IRENA 2023 ≈ 10 GW → max 20 GW
- Onshore wind: IRENA 2023 ≈ 7 GW → max 14 GW

---

## Patch 002: Fix `build_cutout.py` bounds type (2026-06-27)

**File:** `scripts/build_cutout.py` (line 128)

**Problem:**
`atlite.Cutout` expects `bounds` as a tuple, but the code passes a numpy array.

**Fix:**

```python
# Before:
cutout_params["bounds"] = regions.total_bounds + [-d, -d, d, d]

# After:
cutout_params["bounds"] = tuple(regions.total_bounds + [-d, -d, d, d])
```

---

## Patch 003: Add Mexico hydro data (2026-06-28)

**File:** `data/hydro_capacities.csv`

**Problem:**
Mexico was missing from the hydroelectric capacity dataset, causing hydro to be
modeled with default/zero values.

**Fix:**
Added row for Mexico based on CFE/SENER data:

```csv
Mexico,MX,12838.0,0.0,15.0,3.42
```

Values: 12.8 GW discharge capacity, 15 TWh storage, 3.42 GWh avg hourly inflow.
