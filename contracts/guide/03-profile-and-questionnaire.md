# 03 — Choosing a person, the questionnaire, uploads

A **profile** is what the twin knows about one person: where and how they live, their money today, and,
for every spending and income category, a learned typical amount with its uncertainty. Every scenario
run starts from a profile. There are two ways to get one:

| Path | Endpoint | Transactions from | Questionnaire |
|---|---|---|---|
| **A. Demo person** (recommended for the first version) | `POST /profiles/dataset/{id}` | the synthetic data in `Data/` | optional: answers only override the data |
| **B. Own data** | `POST /profiles/upload` | a file the user uploads | required: at least 4 answers |

## A. Demo person

1. `GET /profiles/dataset` → show a picker (name, age, status, city), with filters.
2. On selection: `POST /profiles/dataset/{id}` with an empty body → profile.
3. Show the questionnaire **pre-filled from the profile** (mapping below). Keep an `answers` object in
   the frontend state with **every answer the user has changed so far**. On each change, send that
   **whole object** with the same call; it rebuilds the profile under the same id.

   **Important:** each call starts again from the data plus the answers in *that* call; earlier calls are
   not remembered. If you send `{about.housing_rooms: "2"}` and later only
   `{habits.risk_tolerance: "high"}`, the rooms go back to the data's value. Always send all overrides
   together.

### Suggested demo personas

All 1,200 people can be simulated, but their synthetic rents and health premiums are not calibrated to real Swiss
prices: rents are about 1.8× typical on average, and premiums lower than real ones. These people pay
close to typical rent, so moves and comparisons look most realistic:

| id | Who | Good for showing |
|---|---|---|
| `P00001` | Alexia, 21, student, Lausanne, lives alone | Master vs. job now vs. PhD; move for studies; first job in Zurich vs. Lausanne (this is the person in `contracts/examples/`) |
| `P00114` | Mara, 26, employed, Bern | Move to Zurich, change job, invest monthly, later buy a flat |
| `P00195` | David, 27, self-employed, Neuchâtel, shared flat | Move into own flat, career break |
| `P00012` | Felix, 46, employed, Zurich, family | Reduce workload, buy a home |

## B. Own data (upload)

### Upload format

CSV (with a header row) or a JSON array of objects. One row per transaction:

| Column | Required | Format | Example |
|---|---|---|---|
| `date` | yes | `YYYY-MM-DD` | `2025-01-02` |
| `amount_chf` | yes | number; **negative = money out**, positive = money in | `-447.98` |
| `category` | yes | one of the categories below (case and `-`/space are forgiven: `Housing rent` works) | `health_insurance` |
| `transaction_id` | no | text; duplicates are dropped | `T-0005` |
| `description` | no | text (not used for categorisation yet) | `Health insurance premium` |
| `transaction_type` | no | `income` / `expense` | `expense` |
| `currency` | no | must be `CHF` if present | `CHF` |

Categories understood today: `salary_or_support`, `annual_bonus`, `housing_rent`, `health_insurance`,
`transport`, `telecom`, `utilities`, `groceries`, `pharmacy`, `restaurants`, `retail`, `leisure`, `travel`,
`unexpected_expense`, `education` (study costs). These are the ledger categories of the challenge data; see
`modelling/config/category_map.csv`. Rows with any other category are kept as `other_expense` (money out) or
`other_income` (money in), with the warning `UNKNOWN_CATEGORY`.

```csv
transaction_id,date,transaction_type,category,amount_chf,currency,description
T-0005,2025-01-01,expense,telecom,-34.57,CHF,Mobile and internet
T-0004,2025-01-02,expense,health_insurance,-447.98,CHF,Health insurance premium
```

**Not supported yet:** a raw bank export where only a free-text description says what a payment was.
Rows must already carry one of the categories above. If you need a demo with "own" data, export a demo
person's rows from `Data/synthetic-transactions.csv` (filter on `profile_id`; the columns already match).

Ideally the file covers **12–24 months**. With fewer months the profile is less certain, and the
result shows this as wider ranges and a lower confidence.

**After every upload, check the profile** before running scenarios:

- `history.months_used`: complete months used. The last month of a file is dropped if it is incomplete,
  and so is any month after `as_of_date`; both are listed in `history.dropped_months`. With `0` months
  (e.g. every row invalid) the API still returns a profile (200) built only from typical values of
  similar people, with warnings such as `ROWS_DROPPED_INVALID` and `INSUFFICIENT_HISTORY`: tell the user
  the file could not be used.
- `warnings[]`: show them (codes below).
- `as_of_date` (optional form field, `YYYY-MM-DD`) sets "today": data after it is ignored. A date later than
  the data is ignored too. A malformed date gives `422` (`as_of_date must be a date YYYY-MM-DD`).

### Start without transactions (questionnaire only)

Upload a CSV that has **only the header line** and give `as_of_date`:

```bash
printf 'date,amount_chf,category\n' > empty.csv
curl -s -X POST http://localhost:8000/profiles/upload \
  -F transactions=@empty.csv -F as_of_date=2026-11-30 \
  -F 'answers={"schema_version":"1.0.0","answers":{"about.age":24,"about.canton":"VD","about.employment_status":"student","money.cash_today_chf":8000}}'
```

Tested on 2026-12-03: the profile is built from typical values of similar people (peer group by employment status
and age), with warnings such as `INSUFFICIENT_HISTORY` and `ASSUMPTION`, confidence about 0.06, and scenarios run normally.
Without `as_of_date` the API answers `422` ("cannot tell which month the profile is for"). Tell the user plainly:
"The twin does not know your spending yet; it uses typical values of people like you." The questions
`money.monthly_net_income_chf` and `money.monthly_rent_chf` are shown in this case (`_system.has_transactions` =
false) but are **not used by the model yet**; do not ask them, or say they are for later. A typed name
(`display_name`) is not stored.

### Minimum answers for an upload

`about.age`, `about.canton`, `about.employment_status`, `money.cash_today_chf`. Everything else has a
default (used defaults are reported as `ASSUMPTION` warnings). Without these four the API answers
`422 PROFILE_INPUT_ERROR` and names the missing ones. Note that `money.cash_today_chf` has
`"required": false` but `"required_in": ["upload"]` in the questionnaire (see the table below).

## The questionnaire: how to render it

`GET /questionnaire` returns `{schema_version, title, description, question_types, sections[]}`.
Each section is `{id, title, description, questions[]}`. Each question has:

| Field | Meaning | What the UI does |
|---|---|---|
| `id` | e.g. `about.age` | key in the answers object |
| `type` | `single_choice`, `number`, `currency`, `month`, `boolean`, `text`, `list` | which input component |
| `label`, `help` | text | label and help tooltip |
| `required` | bool | **ask the user** (show it as a normal, non-optional field); the backend still has a default for most of them, so it never rejects a missing one except the four upload minimums above |
| `required_in` | e.g. `["upload"]` | strictly required in that mode: the backend rejects the upload without it (today only `money.cash_today_chf`) |
| `default` | value | pre-select it; you may omit the answer, because the backend uses the same default |
| `options` | `[{value, label}]` | inline choices |
| `options_source` | `"catalog:<kind>"` | load `GET /catalog/options/<kind>` |
| `depends_on` | `{question, filter_key}` | filter options: keep those whose `extra[filter_key]` equals the answer of `question` (e.g. cities of the chosen canton) |
| `show_if` | `{question, in: [...]}` | show only if that answer is in the list; `_system.has_transactions` is **true** for demo people and uploads, so the questions that depend on it ("your rent", "your net income") are hidden in both paths today |
| `min`, `max`, `unit` | numbers, text | validation and suffix (`%`, `years`, `CHF`) |
| `item_fields` | for `list` | each list item is an object with these sub-fields (same rules) |
| `maps_to` | path in the profile | where the answer ends up (useful for pre-filling, see below) |

Answer formats:

| `type` | Send | Example |
|---|---|---|
| `number`, `currency` | number | `"about.age": 30`, `"money.cash_today_chf": 5000` |
| `single_choice` | the option's `value` exactly as given in `options` (usually a string, e.g. rooms `"2"`; for `habits.spending_flexibility_pct` the values are numbers `0`, `10`, `20`, `30`) | `"about.housing_rooms": "2"` |
| `month` | `"YYYY-MM"` | `"money.income_ends_month": "2027-08"` |
| `boolean` | `true` / `false` | |
| `list` | array of objects with the `item_fields` ids | `"goals.list": [{"name": "Trip", "type": "travel", "target_chf": 3000, "target_month": "2028-06", "priority": "medium"}]` |

Wrap the answers: `{"schema_version": "1.0.0", "answers": { … }}`. Both keys are required; without
`schema_version` the error message is confusing (`'answers' does not match any of the regexes`). Omit
unanswered questions; don't send `null` for them.

**Percent fields:** the debt `annual_interest_rate` is entered in % (e.g. `3.5`); the backend converts it.
`habits.spending_flexibility_pct` is a choice whose values are already numbers in %.

### Which questions to show first (recommended for version 1)

25 questions are too many for a first screen. Show these **9 core questions** (two short screens), and
put the rest behind "More details (optional)":

| Screen | Question id | Why it matters |
|---|---|---|
| About you | `about.age` | age-dependent rules (pension contributions, health premiums, unemployment benefits) |
| | `about.canton` + `about.city` | tax, rent, health premium of where you live |
| | `about.housing_rooms` | the typical rent you are compared with, and the default flat size after moves (today's rent itself is learned from the transactions, so changing this alone does not change the "nothing changes" branch) |
| | `about.household_adults` + `about.household_children` | tax, health premiums |
| | `about.employment_status` (+ `about.occupation_id`, `about.workload_pct` if working) | today's job and the risk of losing it |
| | `about.education_completed` (+ `about.education_in_progress`) | salary after studies |
| Money and goal | `money.cash_today_chf` | starting balance (required for uploads) |
| | `goals.list` (one goal is enough) | goal probabilities in the result |
| | `habits.risk_tolerance` | how savings are invested |

For a **demo person**, pre-fill the "About you" screen from the profile and let the user confirm or
change it. Send the answers the user actually changed (all of them, every time). "More details" covers
`money.investments_chf`, `money.debts`, `money.income_ends_month`, `habits.lifestyle_when_income_rises`,
`habits.spending_flexibility_pct`, `habits.emergency_buffer_chf`, `habits.planned_changes`,
`habits.monthly_saving_chf`. Their defaults are listed in the result under "assumptions".

### Pre-filling from a profile

| Question | Profile field |
|---|---|
| `about.age` | `context.age` |
| `about.canton` | `context.canton` |
| `about.city` | `context.city_id` |
| `about.housing_rooms` | `context.housing_rooms` |
| `about.household_adults` / `_children` | `context.household.adults` / `.children` |
| `about.employment_status` | `context.employment.status` |
| `about.workload_pct` | `context.employment.workload_pct` |
| `about.occupation_id` | `context.employment.occupation_id` (**`null` for all demo people**: leave the field empty) |
| `about.education_completed` / `_in_progress` / `_field` | `context.education.highest_completed` / `.in_progress` / `.field_id`. **`highest_completed` is `"unknown"` for most non-student demo people**, which is not an option of the question: leave it unselected and don't send it unless the user picks a value |
| `money.cash_today_chf` | `state.cash_chf` |
| `money.investments_chf` | `state.investments_chf` |
| `money.debts` | `state.debts[]`: same fields, but `annual_interest_rate` is a **fraction** in the profile (`0.0769`) and **percent** in the question (`7.69`): multiply by 100 |
| `money.income_ends_month` | `preferences.income_ends_month` |
| `goals.list` | `goals[]` (without `goal_id`) |
| `habits.lifestyle_when_income_rises` | `preferences.lifestyle_choice` (`keep_same`, `moderate`, `follow_income`) |
| `habits.risk_tolerance`, `habits.monthly_saving_chf`, `habits.spending_flexibility_pct`, `habits.emergency_buffer_chf`, `habits.planned_changes` | `preferences.` + the same name |

The `maps_to` field of each question gives the same path, so you can pre-fill generically, applying the three
special cases above (unknown education, debt rate in %, `null` occupation).

## What to show from the profile

The profile is also worth showing ("this is what your twin learned"). Real example for P00001:

```json
{
  "profile_id": "P00001", "display_name": "Alexia", "source": "dataset", "as_of_month": "2026-12",
  "history": {"first_month": "2025-01", "last_month": "2026-12", "months_used": 24, "transactions_used": 454},
  "state": {"cash_chf": -16741.11, "investments_chf": 0.0, "debts": []},
  "context": {"age": 21, "canton": "VD", "city_id": "lausanne", "household": {"adults": 1, "children": 0},
              "housing_rooms": "1", "employment": {"status": "student", "workload_pct": 0.0, "occupation_id": null},
              "education": {"highest_completed": "matura", "in_progress": "bachelor_uni", "field_id": null}},
  "confidence": {"overall": 0.815, "projected_overall_after_6_more_months": 0.831,
                 "net_flow_mean_chf": -1078.62, "net_flow_ci90_chf": [-1225.27, -948.04], "by_category": {"rent": 0.66, "…": 0}},
  "categories": [{"category": "rent", "label": "Rent", "class": "context_cost", "direction": "out", "months_observed": 24,
                  "stream": {"mean_chf": 900.06, "ci90_chf": [896.23, 903.9], "noise_sd_chf": 11.46},
                  "personal_factor": {"value": 0.97, "reference": {"value_chf": 924.0, "source_id": "fso_rents_by_rooms_cities_2022_2024"}}}],
  "warnings": [{"code": "ASSUMPTION", "message": "…"}]
}
```

Suggested profile screen:

- **Monthly picture:** one row per category: `label`, `stream.mean_chf` per month, the range
  `ci90_chf`, and `direction` (in or out). Category `class`: `income`, `context_cost` (depends on where
  you live: rent, health, transport), `habit_cost` (your habits), `shock` (irregular, e.g. unexpected
  expenses), `decision_cost` (e.g. study costs). Event-type categories (bonus, unexpected expenses) have
  `event` instead of `stream`: `event.probability` per eligible month, `event.eligible_months` (e.g. `[12]` for
  a December bonus) and the typical size `event.size_median_chf`.
- **Compared with typical:** `personal_factor.value` = your amount ÷ the typical amount for your
  place and home (e.g. "you pay 0.97× the typical rent for a 1-room flat in Lausanne"), with the source.
- **Confidence:** `confidence.overall` as a percentage: "How well the twin knows your habits: 82 %".
  It rises with more months of data (`projected_overall_after_6_more_months`). It is **not** a
  probability that a prediction is right; don't present it as accuracy.
- **Net flow:** `net_flow_mean_chf` = typical monthly income minus spending (negative = spending more
  than earning).
- **Warnings:** show `warnings[].message` in a small "notes" area. Codes you may see: `ASSUMPTION`
  (a default was used), `REFERENCE_MISSING`, `REFERENCE_FALLBACK`, `FACTOR_CLAMPED`, `CATEGORY_NOT_OBSERVED`,
  `INSUFFICIENT_HISTORY`, `ROWS_DROPPED_INVALID`, `DUPLICATE_TRANSACTIONS`, `SIGN_MISMATCH`,
  `FUTURE_TRANSACTIONS`, `UNKNOWN_CATEGORY`, `CITY_UNKNOWN`, `PEER_GROUP_FALLBACK`. The `message` is always
  readable; show it as it is.
- **`model`** of a category: `stream` = a regular monthly amount (rent, groceries); `event` = something that
  happens in some months only (bonus, unexpected expenses).

Note: `state.cash_chf` can be negative for synthetic people (an overdraft in the data). The simulation
handles it.
