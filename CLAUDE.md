# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

PyPSA-Earth is a Snakemake workflow that builds and solves open energy-system optimization models for any country in the world, covering both power-only and sector-coupled (electricity, heat, transport, industry, hydrogen) studies. It is a downstream sibling of PyPSA-Eur; much code is copied/adapted from there, and PyPSA itself is the underlying network/optimization library.

There is **no application to run** — everything is executed as Snakemake rules that chain Python scripts together, pulling open data automatically and producing solved network `.nc` files under `results/`.

## Environment

Two interchangeable ways to get dependencies (use whichever is already set up; this checkout has `.pixi/`):

```bash
pixi install && pixi shell          # pixi (preferred here; pixi.toml is source of truth)
conda activate pypsa-earth          # or conda, from envs/<os>.lock.yaml
```

Solvers HiGHS (open, recommended), GLPK, and Gurobi (license required) are all installed by the env.

## Config workflow

Country configs live in `configs/<COUNTRY>/`. To activate a country config, copy it to root:

```bash
copy configs\MX\elec.yaml config.yaml
```

Always edit the source in `configs/MX/elec.yaml`, then copy to root before running.

## Common commands

```bash
# Dry-run the default workflow (shows the rule DAG without executing)
snakemake -j 1 solve_all_networks -n

# Run the power workflow / sector workflow
snakemake -j4 solve_all_networks
snakemake -c4 solve_sector_networks --configfile config.tutorial.yaml test/config.sector.yaml

# Build a single output by naming its file or rule (Snakemake resolves dependencies)
snakemake -j1 results/networks/elec_s_10_ec_lcopt_Co2L-3H.nc
snakemake -j1 add_electricity

# Force re-run a rule and everything downstream
snakemake -j1 <rule> --forcerun <rule>
snakemake -j4 solve_all_networks -R add_electricity

# Full integration test suite (runs several workflows end-to-end — slow)
make test
# A single integration scenario:
snakemake solve_all_networks -call --configfile config.tutorial.yaml test/config.test.yaml

# Linting / formatting (required before commits)
pre-commit install      # once, to run automatically on git commit
pre-commit run --all
```

There is no separate unit-test framework — "tests" are full Snakemake runs over the configs in `test/*.yaml`, each of which overlays `config.tutorial.yaml`. CI (`.github/workflows/test.yml`) runs the full matrix on Linux and a reduced check on macOS/Windows.

## Architecture

**Snakemake is the orchestrator.** `Snakefile` (root) declares ~60 rules; each rule's `script:` points at a file in `scripts/`. Rules pass inputs/outputs/params via the `snakemake` object — scripts almost never call each other directly. Sector-coupling rules live in the included `Snakefile`/rules within the same file. Read `Snakefile` to understand data flow, not the scripts' imports.

**Script convention.** Every script in `scripts/` ends with:
```python
if __name__ == "__main__":
    if "snakemake" not in globals():
        from _helpers import mock_snakemake
        snakemake = mock_snakemake("<rule_name>")
    configure_logging(snakemake)
    ...
```
`mock_snakemake()` (in `scripts/_helpers.py`) reconstructs the `snakemake` object from the config so a script can be run/debugged standalone exactly as the rule would. `scripts/_helpers.py` is the shared utility hub (country lists, logging, config versioning, paths like `BASE_DIR`).

**Pipeline shape (power):** `retrieve_databundle_light` → `build_shapes` → `clean_osm_data`/`build_osm_network` → `base_network` → `build_bus_regions` → `build_renewable_profiles` + `build_powerplants` + `build_demand_profiles` → `add_electricity` → `simplify_network` → `cluster_network` → `add_extra_components` → `prepare_network` → `solve_network`. Sector workflow branches off after clustering through the `prepare_sector_network` / `solve_sector_networks` rules.

**Output naming is wildcard-encoded.** Result filenames like `elec_s{simpl}_{clusters}_ec_l{ll}_{opts}.nc` carry the scenario as wildcards (constrained in `Snakefile`'s `wildcard_constraints`): `simpl`/`clusters` = network simplification/clustering, `ll` = line limit (e.g. `copt`, `v1.25`), `opts` = run options (e.g. `Co2L-3H`). The `scenario:` block in config expands these.

## Configuration

Config is layered (later overrides earlier), assembled in `Snakefile`:
`config.default.yaml` → `configs/bundle_config.yaml` → `configs/powerplantmatching_config.yaml` → `config.yaml`.

- `config.default.yaml` — the full annotated reference of every option. **Do not** put run-specific values here.
- `config.yaml` — the active local run config (gitignored-style working file; copied from `config.tutorial.yaml` to get started).
- `config.tutorial.yaml` — minimal known-good config used as the base for all tests.
- `configs/scenarios/`, `configs/<COUNTRY>/` — per-scenario and per-country overlays.
- `test/config.*.yaml` — overlays applied on top of `config.tutorial.yaml` for each integration test (sector, myopic, monte_carlo, landlock, custom).

When changing config, edit `config.default.yaml` for new keys (a pre-commit hook regenerates doc snippets from it), and bump the version key if `check_config_version` requires it.

## Conventions that will trip you up

- **REUSE / SPDX licensing is enforced** by pre-commit. Every new file needs an SPDX header (see existing files: `AGPL-3.0-or-later` for code, `CC-BY-4.0` for docs, `CC0-1.0` for trivial config). The `reuse` hook fails CI otherwise.
- **Formatting is enforced**: Black + isort (black profile) for Python, snakefmt for the Snakefile, plus yaml formatting/linting. Run `pre-commit run --all` before committing.
- Python is pinned `>=3.10,<3.12` and `numpy<2` — respect existing version ceilings in `pixi.toml` rather than upgrading casually.
- Document user-facing changes by adding a bullet to `doc/release-notes.md` under "Upcoming release" with the PR link (the project expects this in PRs).
- Docs are MkDocs (`mkdocs.yml`), built from `doc/`; API docs are generated from script docstrings via mkdocstrings.
