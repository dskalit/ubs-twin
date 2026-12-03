
# Proposed Judging Rubric — 100 Points

**AI Financial Twin Challenge | Technology-Neutral Evaluation Framework**

> **Original evaluation methodology and framework development:** Stefania Stan.
>
> **Status:** Proposed evaluation framework established by the original challenge creator. Weights, thresholds and additional assessment considerations may be refined in consultation with jury members and relevant organizers, subject to official competition rules.
>
> This rubric is designed to ensure a fair, transparent, consistent and **technology-neutral** assessment of all solutions.
>
> Reuse, reproduction, adaptation and internal or external distribution are subject to appropriate authorization, explicit attribution and applicable intellectual property policies.


## Scoring categories

| Category | Points | What judges look for |
|---|---:|---|
| Financial modelling and correctness | 25 | Coherent state, cash flows, assets/liabilities, correct units, defensible equations and constraints |
| Scenario and counterfactual exploration | 20 | Meaningful decisions, baseline vs alternative, life-event effects, editable assumptions, comparisons |
| Technical execution and validation | 15 | Working implementation, reproducibility, tests, robustness, appropriate architecture |
| User experience and communication | 15 | Intuitive interaction, readable outputs, accessible explanations and trade-offs |
| Innovation and conceptual depth | 15 | Originality, ambition, meaningful use of chosen techniques, insightful interaction design |
| Responsible design and transparency | 10 | Synthetic/licensed data, provenance, limitations, uncertainty, no unsupported guarantees |
| **Total** | **100** | |

## Score anchors for each category

Score each category from 0–4, then calculate:

$$
\text{Category points} = \text{Category weight} \times \frac{\text{Score (0–4)}}{4}
$$

| Score | Meaning |
|---|---|
| 0 | Not demonstrated |
| 1 | Attempted; substantial gaps |
| 2 | Functional in part; important limitations |
| 3 | Clear, credible, mostly complete |
| 4 | Excellent evidence, well-tested, compelling |

Use evidence rather than subjective impressions. Half-points may be used if the organizers permit.

## Category guidance

### 1. Financial modelling and correctness (25)

- Financial state is explicit and meaningful.
- Calculations reconcile where applicable.
- Periods, currencies, and units are consistent.
- Income, taxes, transfers, investment flows, and debt are not double-counted.
- Constraints such as liquidity or debt servicing are represented or acknowledged.
- Assumptions are documented, not invented silently.

### 2. Scenario and counterfactual exploration (20)

- A user can change a meaningful decision or condition.
- Alternatives are compared against a clear baseline.
- Changes propagate through the model.
- Life events may affect multiple financial variables.
- Outputs reflect assumptions and trade-offs, not guaranteed futures.
- Combining scenarios or exploring sensitivity earns credit when executed well, but is not mandatory.

### 3. Technical execution and validation (15)

- Prototype runs and demonstrates a complete path.
- Inputs and outputs are traceable.
- At least basic tests or sanity checks are shown.
- Failures and infeasible states are handled appropriately.
- Chosen technology serves the user problem.
- Sophisticated methods are credited only when their value is demonstrated.

### 4. User experience and communication (15)

- Users can understand and navigate the experience.
- Visuals, text, game mechanics, or agent responses match calculated outcomes.
- Assumptions and limitations can be inspected.
- The experience helps users reason about trade-offs.
- Accessibility and clear communication are considered.

### 5. Innovation and conceptual depth (15)

- Original framing or interaction.
- Interesting modelling, game, simulation, AI, or optimization design.
- Well-motivated technical choices.
- Creative exploration of decisions or constraints.
- Novelty is balanced with credible implementation.

### 6. Responsible design and transparency (10)

- No confidential or real personal financial records.
- Third-party data/tool licenses respected.
- Source and synthetic data provenance identified.
- Simulations distinguished from forecasts and advice.
- Uncertainty, assumptions, and failure modes communicated.
- AI-generated narratives do not replace verified calculations.

## Technology-neutrality examples

A **Godot financial life simulator**, **Python simulation**, **LLM-assisted interface**, **causal model**, **RL environment**, or **quantum-classical experiment** can each receive full marks if the evidence meets the criteria.

No points are awarded merely for using a named technology. Conversely, a team should not lose points for choosing a simple but correct approach.

## Suggested judging process

1. Judges review the same demo evidence.
2. Each judge scores independently.
3. Scores are normalized only if the organizers approve a process.
4. Judges discuss substantial disagreements with reference to evidence.
5. Organizers confirm tie-breaking and any award categories in advance.

## Optional tie-break order (subject to approval)

1. Financial correctness and defensible assumptions.
2. Scenario exploration and user understanding.
3. Responsible design.

## Non-goals

- Do not rank teams by claimed investment returns.
- Do not require predictions or forecasting accuracy.
- Do not reward unnecessary complexity.
- Do not treat a persuasive chatbot explanation as proof of correct mathematics.
