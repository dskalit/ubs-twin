# Frontend integration guide: start here

This guide is for whoever builds the user interface. It explains how the backend works and how to call it:
which endpoints, in which order, what to send, what comes back, and what to show to the user.
Every example in it comes from the real backend (state of `main`, 2026-12-03), and the guide was
checked end to end against a running server. Numbers on your machine may differ in the last digits.

## What the backend does

The backend is a **financial twin**. It learns a person's financial habits from their transactions (and a
short questionnaire). It then simulates **thousands of possible futures** for each life choice the user
wants to compare: studying, taking a job, moving to another city, and so on. For every choice it returns:

- how cash, investments, debt and net worth develop month by month or year by year, as a **range**
  (e.g. "in 90 % of simulated futures between CHF 31,000 and CHF 262,000"), not a single number;
- the chance of reaching each of the user's goals;
- a comparison with "nothing changes";
- what drives the uncertainty, and which information would reduce it;
- for every amount, **where it comes from**: formula, inputs, and the official sources, each with a
  **link to the original publication** (e.g. the FSO table the rent comes from).

The frontend never computes any of this. It collects inputs, sends them, and displays the result.

## The flow in one picture

```
 ┌───────────────────────┐   GET /profiles/dataset            (list of 1,200 demo people)
 │ 1. Choose a person    │   POST /profiles/dataset/{id}      (build profile from their data)
 │    or upload own data │   POST /profiles/upload            (own transactions + answers)
 └──────────┬────────────┘
            ▼
 ┌───────────────────────┐   GET /questionnaire               (the questions, rendered from JSON)
 │ 2. Short questionnaire│   answers are sent with step 1 (rebuild the profile when they change)
 └──────────┬────────────┘
            ▼
 ┌───────────────────────┐   GET /catalog/events              (the choices and their form fields)
 │ 3. Build choices      │   GET /catalog/options/{kind}      (dropdowns: cities, universities, …)
 │    (decision tree)    │
 └──────────┬────────────┘
            ▼
 ┌───────────────────────┐   POST /scenarios/run              (1–4 s; identical requests are cached)
 │ 4. Compare futures    │   GET /sources/{source_id}         (details of a cited source)
 └───────────────────────┘
```

## Read in this order

| File | What you learn |
|---|---|
| [01-run-the-backend.md](01-run-the-backend.md) | Install and start the API locally in 5 minutes; check it works |
| [02-api-reference.md](02-api-reference.md) | Every endpoint: method, path, request, response, errors, real examples |
| [03-profile-and-questionnaire.md](03-profile-and-questionnaire.md) | Choosing a person, the questionnaire (how to render it, which questions to show first), uploads |
| [04-scenarios-and-choices.md](04-scenarios-and-choices.md) | The decision tree, every choice type with all its fields, how to build the request |
| [05-reading-the-result.md](05-reading-the-result.md) | Every field of the result, what it means, and where to show it |
| [06-display-rules.md](06-display-rules.md) | Rules the UI must follow (ranges, probabilities, disclaimer, sources) and chart suggestions |
| [07-errors-limits-caching.md](07-errors-limits-caching.md) | Error format and codes, size and time limits, caching, CORS |
| [08-frontend-build-plan.md](08-frontend-build-plan.md) | A suggested order of screens and milestones with acceptance checks |
| [09-limitations-and-roadmap.md](09-limitations-and-roadmap.md) | What is not built yet and what will change |

## Ground rules (short version)

1. **Render forms from the JSON the backend sends**: the questionnaire from `GET /questionnaire` and
   the choice forms from `GET /catalog/events`. Never hard-code a list of questions, choices or
   parameters. New choices then appear in the UI without frontend changes.
2. **Shapes are fixed by JSON Schemas** in [`contracts/`](../): `scenario-request.schema.json`,
   `scenario-result.schema.json`, `profile.schema.json`, `questionnaire-answers.schema.json`,
   `error.schema.json`. A valid example of each is in [`contracts/examples/`](../examples/). The
   result example is real engine output for the demo person P00001 ("Alexia").
3. **Always show ranges, not single numbers**, always show the disclaimer and the assumptions, and
   offer "where does this come from?" for amounts, with links to the original sources (see
   [06-display-rules.md](06-display-rules.md) and [05 → Sources](05-reading-the-result.md#sources-linking-every-number-to-the-original-publication)).
4. **Money is CHF as plain numbers; months are `YYYY-MM`; probabilities are fractions 0–1.**
5. If something in this guide disagrees with a schema in `contracts/`, the schema wins; please tell the
   modelling owner so the guide can be fixed.

## Ten-minute quick start

```bash
# 1. start the backend (details in 01-run-the-backend.md)
cd modelling && ../.venv/bin/uvicorn fintwin.api.app:app --reload --port 8000

# 2. in another terminal, from the repository root: pick a person, build their profile, run the example choices
curl -s localhost:8000/profiles/dataset | head -c 300
curl -s -X POST localhost:8000/profiles/dataset/P00001 > /tmp/profile.json
curl -s -X POST localhost:8000/scenarios/run \
     -H 'Content-Type: application/json' \
     --data @contracts/examples/scenario-request.example.json > /tmp/result.json
python3 -c "import json; r=json.load(open('/tmp/result.json')); [print(b['branch_id'], '|', b['text']['headline']) for b in r['branches']]"
```

The same calls from TypeScript (any framework):

```ts
const API = "http://localhost:8000";

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(API + path, init);
  const body = await res.json();
  if (!res.ok) throw body.error;            // {code, message, details}, see 07-errors-limits-caching.md
  return body as T;
}

// request = the content of contracts/examples/scenario-request.example.json (copy it into your app)
import request from "./scenario-request.example.json";

const people = await api<any[]>("/profiles/dataset");
const profile = await api<any>("/profiles/dataset/P00001", { method: "POST" });   // builds and stores the profile
const result = await api<any>("/scenarios/run", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ ...request, profile_id: profile.profile_id }),
});
console.log(result.branches.map((b: any) => b.text.headline));
```

## Who to ask

- Backend, model, data, this guide: modelling owner.
- Contract changes are announced in [`contracts/CHANGELOG.md`](../CHANGELOG.md). Versioning rules:
  [plans/05-interfaces-and-api.md](../../plans/05-interfaces-and-api.md) §1.1.
