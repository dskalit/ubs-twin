# 04 — Scenarios: the decision tree and every choice

## Concepts

- A **choice** (called *event* in the contracts) is one thing that happens at a given month, e.g.
  "start a master at UNIL in September 2027" or "move to Zurich into a 1-room flat". Each choice has a
  **template** (its type, e.g. `start_studies`) and **params** (the form fields).
- A **node** groups choices, has a label, and can have children. The **tree** starts at a root node
  ("Today").
- A **branch** (= one scenario shown to the user) is every path from the root to a leaf. A branch contains
  all choices on its path, in order.
- The backend **always adds a baseline**: "Nothing changes" (no choices, `branch_id = "baseline"`). Every
  branch is compared with it.
- `branch_id` is the node ids of the path joined by `/`, e.g. `root/masters/job_zurich`; `label_path`
  holds the node labels, e.g. `["Today", "Master's at UNIL", "Then a job in Zurich"]`.

```
Today (root)                          branches returned:
├── Start working now                 baseline                     "Nothing changes"
│     start_job @0                    root/work_now                "Start working now"
└── Master's at UNIL                  root/masters/job_lausanne    "Master's at UNIL › Then a job in Lausanne"
      start_studies @8                root/masters/job_zurich      "Master's at UNIL › Then a job in Zurich"
      ├── Then a job in Lausanne
      │     start_job @32
      └── Then a job in Zurich
            move @32, start_job @32
```

This is exactly [`contracts/examples/scenario-request.example.json`](../examples/scenario-request.example.json).

### Timing

- `start_month` (`YYYY-MM`) is the first simulated month. Leave it out: the default is the month after
  the profile's `as_of_month` (for the demo people `2027-01`). If you send it, it must be after
  `as_of_month`.
- Every choice has `start_month_offset` = **months after `start_month`** (0 = the first month). The offset
  is always counted from `start_month`, **not** from the parent node. In the example the master starts at
  offset 8 (2027-09), lasts 4 semesters (24 months), and the job after it starts at offset 32 (2029-09).
- An offset must be within the horizon: `0 ≤ offset < horizon_months`.
- Show offsets to the user as real months (e.g. a month picker) and convert:
  `offset = (year − start_year) × 12 + (month − start_month)`.

### A simple UI that covers most needs

Version 1 does not need a full tree editor. Model **scenarios as a flat list**: each scenario is one
child of the root with its own list of choices (≤ 12). That is a tree of depth 1, and it already allows
"master, then job in Zurich" as one scenario with two choices. A tree editor ("and then either … or …")
can come later. It only saves repeating the shared first choices and gives nicer labels.

```json
{"id": "root", "label": "Today", "events": [], "children": [
  {"id": "s1", "label": "Master, then Zurich", "children": [], "events": [ {"…": "start_studies"}, {"…": "move"}, {"…": "start_job"} ]},
  {"id": "s2", "label": "Job now in Lausanne", "children": [], "events": [ {"…": "start_job"} ]}
]}
```

Choices on the **root** apply to every branch (e.g. "I will buy a car for CHF 20,000 in 2028" in all
scenarios).

### Aspects and routes (Life Path design)

The design shows **aspects** (study, career, housing, investing), each with several **routes**, and lets the user
combine one route per aspect. The backend has no "aspect" object; build it from the tree like this:

1. **The chosen path = one leaf.** Put the chosen route of every aspect into one chain: one child of the root
   whose `events` are all the chosen choices, each with its own `start_month_offset` (order does not matter; the
   engine sorts by month). At most **12 choices** per leaf.
2. **Preview a route = a second leaf in the same request.** To show "current path vs this route", send one request
   with two children of the root: the current chain, and the same chain with the one aspect swapped. Both are run
   on the **same simulated futures** (paired), so their difference is precise. With `options.compare_to` set to the
   current chain's branch id (result 1.3.0, see [05](05-reading-the-result.md)), every other branch also gets
   `delta_vs_reference` and conflict lines against it.
3. **Several previews at once:** add one leaf per alternative route (at most **16 leaves** per request,
   `TOO_MANY_BRANCHES` above). 4 study × 3 housing × 3 career routes = 36 combinations is too many: preview
   one aspect at a time, keeping the others at their chosen route.
4. **Fast previews:** `n_paths` 500–1000 and `include_expected_path`, `include_uncertainty_breakdown`,
   `include_value_of_information` set to `false`; when the user picks a route, run the full request (2,000 paths,
   everything on). Identical requests are cached (`X-Cache: hit`), so going back is instant.
5. **Separate requests** (e.g. one per screen) with the same `seed` are reproducible, but their differences are
   **not paired**: subtracting medians of two requests is noisier. Prefer one request per comparison.

Route names, blurbs and presets ("PhD at EPFL", "Cheaper flat") are frontend content; the backend only sees the
choices and their params.

## The request (`POST /scenarios/run`)

| Field | Required | Default | Allowed | Recommendation |
|---|---|---|---|---|
| `schema_version` | yes | — | `"1.0.0"` | constant |
| `profile_id` | yes | — | `P00001`…`P01200` or `U-xxxxxxxx` | from the built profile |
| `tree` | yes | — | node (below) | |
| `request_id` | no | — | text ≤ 80 | **leave it out** or keep it constant: it is part of the cache key, so a new id on every call defeats the cache |
| `start_month` | no | profile `as_of_month` + 1 | `YYYY-MM` after `as_of_month` | leave it out |
| `horizon_months` | no | 120 | 12–360 | 120 (10 years); 360 takes ~15 s |
| `n_paths` | no | 2000 | 200–20000 | keep 2000 (precision is shown with each median) |
| `seed` | no | 0 | ≥ 0 | keep 0: same inputs → same result |
| `options.output_resolution` | no | `"month"` | `"month"`, `"year"` | `"year"` for overviews; `"month"` for a detail chart |
| `options.quantiles` | no | `[5,25,50,75,95]` | 1–9 integers 1–99 | keep the default |
| `options.include_expected_path` | no | `true` | bool | `true` (needed for "where does this come from?") |
| `options.include_uncertainty_breakdown` | no | `true` | bool | `false` for a fast first answer, then `true` |
| `options.include_value_of_information` | no | `true` | bool | same |

Node: `{"id", "label", "events": [...], "children": [...]}`. All four are required; use empty arrays.
Event: `{"id", "template", "label"?, "start_month_offset", "params": {...}}`.

Limits: ids match `^[a-z0-9_-]{1,40}$`; node ids must be unique and event ids must be unique (keeping
all ids unique across the tree is simplest);
at most **16 branches**, at most **12 choices per branch**; labels ≤ 80 characters. Generate ids such as
`s1`, `s1_e2`, and keep human text in `label`.

## Rendering a choice form from the catalogue

`GET /catalog/events` → `{schema_version, description, param_types, templates[]}`. Each template:
`{id, label, phase, description, params[], effects[]}`. Each param:

| Field | Meaning |
|---|---|
| `id` | key in `params` |
| `type` | `choice` (dropdown), `integer`, `number`, `currency` (CHF), `boolean`, `string` |
| `label`, `help`, `unit` | text for the form |
| `required` | must be sent |
| `default` | value used when the param is left out; pre-select it, but you may omit it |
| `options` / `options_source` / `extra_options` | inline options; or load `GET /catalog/options/<kind>`; `extra_options` are **added** to the loaded ones (e.g. `graduate` = "a job matching my degree") |
| `min`, `max` | range check |
| `show_if` | `{param, in}`: show only if another param of the same choice has one of these values |

Show `description` and `effects` on the choice card ("what this choice changes"). Send only params the
user set, plus required ones. Unknown params are rejected (`422 INVALID_PARAMS` names them).

## All choices (current catalogue)

Phases 1 and 2 are live (`GET /catalog/events` lists them). Phase 3 is planned only and hidden by the API. **Always render from the catalogue
response**; the tables below are for orientation.

### `start_studies` — Start studies (phase 1)

Enrol in a degree programme. Tuition is paid each semester; you may move to the university's city. Bachelor and Master: you can keep part of your current income. PhD: paid as a doctoral researcher according to the published salary scale of the university (the national SNSF reference if the university has none in the data), for the whole duration.

| Param | Type | Required | Default | Allowed values / range | Notes |
|---|---|---|---|---|---|
| `institution_id` | choice | yes | — | `GET /catalog/options/institutions` |  |
| `level` | choice | yes | — | `bachelor`, `master`, `phd` |  |
| `field_id` | choice | yes | — | `GET /catalog/options/fields_of_study` |  |
| `duration_semesters` | integer | no | — | 1 – 14 semesters | Default: typical duration of the programme; for a PhD 8 semesters (the SNSF funding period, listed in `assumptions`). |
| `student_origin` | choice | no | `resident` | `resident`, `foreign` |  |
| `relocate` | boolean | no | — |  | Default: yes if the university is in another city. |
| `housing_rooms` | choice | no | — | `room_in_shared_flat`, `1`, `2`, `3` |  |
| `side_income_mode` | choice | no | — | `keep_current`, `fixed`, `none` | Default: `keep_current` for Bachelor and Master, `none` for a PhD (the doctoral salary replaces the current income). |
| `side_income_monthly_chf` | currency | no | — | 0 – | Shown only if `side_income_mode` ∈ ['fixed']. |

Effects shown to the user: Tuition each semester; Current study costs replaced; PhD: doctoral salary from the published scale; Optional move; Degree completed at the end.

### `start_job` — Start a job (phase 1)

Start working. Without a known offer, the salary comes from official statistics for the occupation (or your degree and field) with its spread.

| Param | Type | Required | Default | Allowed values / range | Notes |
|---|---|---|---|---|---|
| `occupation_id` | choice | yes | — | `GET /catalog/options/occupations` + `graduate` |  |
| `city_id` | choice | no | — | `GET /catalog/options/cities` | Default: where you live. |
| `relocate` | boolean | no | `false` |  |  |
| `workload_pct` | integer | no | `100` | 10 – 100 % |  |
| `known_gross_annual_salary_chf` | currency | no | — | 0 – |  |
| `keep_current_income` | boolean | no | `false` |  |  |

Effects shown to the user: Net salary after social contributions and tax; Risk of job loss with unemployment insurance; Spending adjusts to the new income as per your habits.

### `move` — Move (phase 1)

Move to another city. Rent, health insurance, transport and tax follow the new place; your personal habits come with you.

| Param | Type | Required | Default | Allowed values / range | Notes |
|---|---|---|---|---|---|
| `city_id` | choice | yes | — | `GET /catalog/options/cities` |  |
| `housing_rooms` | choice | no | — | `room_in_shared_flat`, `1`, `2`, `3`, `4`, `5_plus` |  |
| `moving_cost_chf` | currency | no | — | 0 – | Default from reference data. |
| `new_lease` | boolean | no | `true` |  |  |

Effects shown to the user: Rent, health insurance and transport recomputed; Tax by the new canton; One-off moving cost.

### `one_off` — One-off expense or income (phase 1)

A single amount in one month, e.g. a car, a wedding, an inheritance.

| Param | Type | Required | Default | Allowed values / range | Notes |
|---|---|---|---|---|---|
| `label` | string | yes | — |  |  |
| `amount_chf` | currency | yes | — | 1 – |  |
| `direction` | choice | no | `out` | `out`, `in` |  |

Effects shown to the user: One amount in the start month.

### `recurring_change` — Change a regular amount (phase 1)

Change one of your spending categories by a percentage, or add a new regular amount.

| Param | Type | Required | Default | Allowed values / range | Notes |
|---|---|---|---|---|---|
| `label` | string | yes | — |  |  |
| `target` | choice | yes | — | `GET /catalog/options/profile_categories` + `new_item` |  |
| `mode` | choice | yes | — | `percent`, `amount` |  |
| `value` | number | yes | — | -100 – 100000 | Percent (-100 to 200) or CHF per month. |
| `direction` | choice | no | `out` | `out`, `in` |  |
| `duration_months` | integer | no | — | 1 – 360 months | Default: until the end. |
| `indexed` | boolean | no | `true` |  |  |

Effects shown to the user: Scales a category or adds a regular amount.

### `change_workload` — Change workload (phase 2)

Work more or fewer hours in your current job.

| Param | Type | Required | Default | Allowed values / range | Notes |
|---|---|---|---|---|---|
| `workload_pct` | integer | yes | — | 10 – 100 % | Share of a full-time job, e.g. 80 for four days a week. Applies to the job you have at that time. |

Effects shown to the user: Gross salary scales with the new workload compared with your current one; Tax and social contributions are recalculated on the new salary.

### `career_break` — Career break (phase 2)

Stop working for some months (travel, family, sabbatical) and return to the same job.

| Param | Type | Required | Default | Allowed values / range | Notes |
|---|---|---|---|---|---|
| `duration_months` | integer | yes | — | 1 – 36 months | You keep your spending habits but earn nothing during the break. |

Effects shown to the user: No salary during the break; No unemployment insurance during the break (no job loss either); The job resumes afterwards at the same salary level.

### `invest_monthly` — Invest every month (phase 2)

Move a fixed amount from cash to investments every month.

| Param | Type | Required | Default | Allowed values / range | Notes |
|---|---|---|---|---|---|
| `amount_chf` | currency | yes | — | 1 – | Moved from cash to investments each month, as long as your cash stays above your emergency buffer. |
| `risk_tolerance` | choice | no | `medium` | `low`, `medium`, `high` | Safe, balanced and growth portfolios have different average returns and ups and downs, based on long-run Swiss data. Past returns are no promise. |

Effects shown to the user: Replaces your current saving habit; Your investments follow the chosen style's returns from the start month.

### `buy_home` — Buy a home (phase 2)

Buy a flat or house with a mortgage. Checks Swiss affordability and equity rules.

| Param | Type | Required | Default | Allowed values / range | Notes |
|---|---|---|---|---|---|
| `price_chf` | currency | yes | — | 50000 – | Purchase price in CHF at the time of buying. Notary and land-register costs are not included. |
| `city_id` | choice | yes | — | `GET /catalog/options/cities` | You move there when you buy. |
| `property_type` | choice | yes | — | `apartment`, `house` |  |
| `rooms` | choice | yes | — | `2`, `3`, `4`, `5_plus` |  |
| `down_payment_chf` | currency | yes | — | 0 – | The cash you put in. Banks usually want at least 20 % of the price, and at least 10 % must be your own cash, not pension-fund money. |
| `mortgage_product` | choice | no | `fixed_10y` | `saron`, `fixed_5y`, `fixed_10y` | The interest rate is the average rate for this product at the time of the purchase and is kept constant. |

Effects shown to the user: Affordability and equity check: if you do not pass, the branch is shown but marked as not feasible; Rent stops; mortgage interest, amortisation and maintenance start; The down payment moves from cash into the home; Home value (follows prices) counts in net worth, the mortgage counts as debt.

### `have_child` — Have a child (phase 3, not available yet)

Child costs, family allowances and childcare; optional workload change.

| Param | Type | Required | Default | Allowed values / range | Notes |
|---|---|---|---|---|---|
| `childcare_days_per_week` | integer | no | `0` | 0 – 5 |  |
| `new_workload_pct` | integer | no | — | 0 – 100 % |  |

Effects shown to the user: Child costs and allowances; Childcare costs; Optional workload change.

### `scholarship` — Scholarship (phase 3, not available yet)

A grant paid monthly for a period.

| Param | Type | Required | Default | Allowed values / range | Notes |
|---|---|---|---|---|---|
| `amount_annual_chf` | currency | yes | — | 1 – |  |
| `duration_months` | integer | yes | — | 1 – 72 months |  |

Effects shown to the user: Monthly income for the duration.

## What each choice does (so the UI can explain it)

- **`start_studies`**: from the start month, the person is a student. Any job ends; tuition is charged
  each semester (by institution and fee category); the current study costs are replaced. With
  `relocate` (default: yes if the university is in another city) the person moves there, by default
  into a room in a shared flat if they live alone. Income during studies: `keep_current` keeps today's
  income (e.g. parents' support, side job), `fixed` uses `side_income_monthly_chf`, `none` stops it.
  At the end the degree counts as completed. If no `start_job` follows, the result carries the warning
  `NO_JOB_AFTER_STUDIES`.
- **`start_job`**: ends any current job (unless `keep_current_income`). Without
  `known_gross_annual_salary_chf` the salary is **uncertain**. For an occupation it comes from the
  official wage statistics of the job's region; for `graduate` it comes from the graduate survey for the
  person's degree and field (rising from year 1 to year 5 after graduation), adjusted to the regional wage
  level. Net pay is computed after Swiss social contributions and the canton's tax. From then on the
  job can be lost (unemployment insurance pays 70–80 % for a limited time), and spending adjusts to the
  new income according to the person's habits. With `relocate: true` and another `city_id`, a move is
  added.
- **`move`**: rent, health insurance, transport and tax follow the new city. Rent uses the official
  average for that city and flat size, adjusted partly to how far above or below typical the person
  pays today. A new lease costs more (new-lease premium). One-off moving cost (default from reference
  data). Habits (groceries, leisure, …) stay. If the person keeps their current job, the net pay changes
  with the new canton's tax.
- **`one_off`**: one amount in one month (`direction` `out` = expense, `in` = income), e.g. a car, a
  wedding, an inheritance.
- **`recurring_change`**: change an existing category by a percentage (`mode: "percent"`, `value` −100 …
  200, e.g. `-20` = spend 20 % less on restaurants), or add a new regular amount (`target: "new_item"`,
  `mode: "amount"`, `value` CHF per month, `direction`). Optionally for `duration_months`; rises with
  inflation unless `indexed: false`. The targets come from `GET /catalog/options/profile_categories?profile_id=…`.
- **Phase 2**: `change_workload` scales the current salary; `career_break` stops the
  salary for some months and resumes the same job; `invest_monthly` invests a fixed amount each month
  (replacing the saving habit); `buy_home` checks Swiss affordability rules (at least 20 % equity, of
  which 10 % not from pension funds; housing costs at an imputed 5 % rate ≤ one third of income). A branch
  that fails these rules is still simulated, but marked `status: "infeasible"`, with the reasons in
  `messages`.

## Recipes (copy and adapt)

All for demo person `P00001` (student in Lausanne). Build the profile first:
`POST /profiles/dataset/P00001`.

**1. Master vs. job now vs. PhD** (3 scenarios):

```json
{"schema_version": "1.0.0", "profile_id": "P00001", "horizon_months": 120,
 "options": {"output_resolution": "year"},
 "tree": {"id": "root", "label": "Today", "events": [], "children": [
   {"id": "job", "label": "Job now", "children": [], "events": [
     {"id": "job_e1", "template": "start_job", "label": "Commercial employee", "start_month_offset": 0,
      "params": {"occupation_id": "commercial_employee"}}]},
   {"id": "msc", "label": "Master at EPFL, then a job", "children": [], "events": [
     {"id": "msc_e1", "template": "start_studies", "label": "Master in computer science", "start_month_offset": 8,
      "params": {"institution_id": "epfl", "level": "master", "field_id": "computer_science"}},
     {"id": "msc_e2", "template": "start_job", "label": "Graduate job", "start_month_offset": 32,
      "params": {"occupation_id": "graduate"}}]},
   {"id": "phd", "label": "PhD at EPFL, then a job", "children": [], "events": [
     {"id": "phd_e1", "template": "start_studies", "label": "PhD in computer science", "start_month_offset": 8,
      "params": {"institution_id": "epfl", "level": "phd", "field_id": "computer_science", "duration_semesters": 8}},
     {"id": "phd_e2", "template": "start_job", "label": "Job after the PhD", "start_month_offset": 56,
      "params": {"occupation_id": "graduate"}}]}
 ]}}
```

> **PhD = paid job.** In Switzerland doctoral candidates are employed by their university. With `level: "phd"`
> the engine pays the **published doctoral salary scale** of the institution for each year of the PhD (ETH
> Zurich, EPFL, UZH, UNIL), or the national SNSF reference (CHF 50,000 a year) for other institutions, then
> warns `REFERENCE_FALLBACK`. The salary goes through normal net pay (social contributions, BVG, tax of the
> canton of residence). There is no job loss during the fixed-term contract; after the PhD the normal rules
> apply. Without `duration_semesters` a PhD lasts 8 semesters (the SNSF funds at most 4 years; listed in `assumptions`).
> `side_income_mode` defaults to `none` for a PhD (the salary replaces the current income);
> `keep_current` adds the current income on top. At the end, the degree becomes `phd`, so a following
> `start_job` with `occupation_id: "graduate"` uses the PhD graduate salaries.
>
> **Show the justification:** the trace of the item `salary:<event_id>` has one input per year of the PhD,
> "gross annual salary of the doctoral scale, year 1 of the PhD" (EPFL: CHF 55,225), with `source_id` and
> `source_note` (where the figure is on the official scale), plus the wage-index growth to the start month. Link it as in [05 § Sources](05-reading-the-result.md) so the user can open the university's page
> and find the same number.

**2. Where to live: compare flats in Zurich** (moves 3 months from now):

```json
{"schema_version": "1.0.0", "profile_id": "P00001", "horizon_months": 36, "options": {"output_resolution": "year"},
 "tree": {"id": "root", "label": "Today", "events": [], "children": [
   {"id": "zh_room", "label": "Zurich, shared flat", "children": [], "events": [
     {"id": "zh_room_e1", "template": "move", "start_month_offset": 3, "params": {"city_id": "zurich", "housing_rooms": "room_in_shared_flat"}}]},
   {"id": "zh_1", "label": "Zurich, 1 room", "children": [], "events": [
     {"id": "zh_1_e1", "template": "move", "start_month_offset": 3, "params": {"city_id": "zurich", "housing_rooms": "1"}}]},
   {"id": "zh_2", "label": "Zurich, 2 rooms", "children": [], "events": [
     {"id": "zh_2_e1", "template": "move", "start_month_offset": 3, "params": {"city_id": "zurich", "housing_rooms": "2"}}]}
 ]}}
```

The monthly rent of each option after the move is in `branches[].expected_path.line_items[]` with
`item_id = "rent"` (see [05](05-reading-the-result.md#expected_path-where-does-the-money-go-and-where-does-this-come-from)).

**3. Spend less and save for a trip:** `recurring_change` with
`{"label": "Fewer restaurant visits", "target": "restaurants", "mode": "percent", "value": -30}`, plus a goal
`{"name": "Trip", "type": "travel", "target_chf": 3000, "target_month": "2028-06", "priority": "medium"}`
sent as an answer (`goals.list`) when the profile is built.

**4. A one-off:** `{"template": "one_off", "start_month_offset": 14, "params": {"label": "Car", "amount_chf": 18000}}`.
