# Reference data

Facts about the world (salaries, rents, health insurance, tax, tuition, rates, labour market, rules) that the
Financial Twin uses to model choices. Every value has a source.

Full specification: [plans/02-reference-data.md](../plans/02-reference-data.md).

| Path | Content |
|---|---|
| `catalog.csv` | every planned table: priority, keys, metrics, status |
| `sources.csv` | one row per source (provider, dataset, URL, retrieval date, licence) |
| `tables/` | cleaned tables, one CSV per table, common format (plan 02 §3) |
| `raw/` | downloaded originals; git-ignored unless the licence allows redistribution |
| `scripts/` | `build_<table>.py`: raw → table, reproducible |

Common columns of every value table, after its key columns:
`metric, stat, value, unit, period, source_id, quality, notes`.

Before adding data, read plan 02 §8 (collection workflow). Never invent a value: leave it out and let the
fallback (city → canton → region → CH) apply, or add an explicit `placeholder` row.
