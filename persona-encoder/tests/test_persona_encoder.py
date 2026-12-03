"""Fast checks that need no data files and no training run.

    python -m pytest tests          (or: python -m unittest discover -s tests)
"""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from persona_encoder import config  # noqa: E402
from persona_encoder.data import EventStore, restrict, split_by_source, split_profiles  # noqa: E402
from persona_encoder.features import Prior, aggregate_features, estimate_level  # noqa: E402
from persona_encoder.model import IGNORE, PersonaEncoder, mask_events, pad_batch  # noqa: E402
from persona_encoder.tokenizer import MASK, UNK, EventTokenizer  # noqa: E402


def toy_ledger() -> pd.DataFrame:
    rows = []
    for pid, salary in (("P1", 5000.0), ("P2", 1200.0)):
        for month in range(1, 13):
            rows += [(f"{pid}-{month:02d}-a", pid, f"2025-{month:02d}-03", "housing_rent", -900.0),
                     (f"{pid}-{month:02d}-b", pid, f"2025-{month:02d}-10", "groceries", -45.0),
                     (f"{pid}-{month:02d}-c", pid, f"2025-{month:02d}-25", "salary_or_support", salary)]
    ledger = pd.DataFrame(rows, columns=["transaction_id", "profile_id", "date", "category", "amount_chf"])
    ledger["date"] = pd.to_datetime(ledger["date"])
    return ledger


class TokenizerTest(unittest.TestCase):
    def setUp(self):
        self.tok = EventTokenizer(["groceries", "housing_rent", "salary_or_support"])

    def test_amount_buckets_follow_edges_and_ignore_sign(self):
        buckets = self.tok.amount_ids([9.99, 10, 14.99, -15, 15_000, 1e6]) - 2
        np.testing.assert_array_equal(buckets, [0, 1, 1, 2, 20, 20])

    def test_plan_edges_are_kept(self):
        for edge in (10, 50, 200, 1000):
            self.assertIn(edge, config.AMOUNT_EDGES_CHF)

    def test_recency_is_log_scaled(self):
        # same day, yesterday, a week, a year, fourteen months, far past (capped)
        buckets = self.tok.recency_ids([0, 1, 7, 365, 425, 10_000]) - 1
        np.testing.assert_array_equal(buckets, [0, 1, 3, 8, 8, 10])

    def test_events_after_the_as_of_date_are_rejected(self):
        with self.assertRaises(ValueError):
            self.tok.recency_ids([-1])

    def test_relative_amount_is_against_the_category_median(self):
        # rent-like category: median of 100, 104, 121, 50 is 102; groceries has one event
        ids = self.tok.relative_ids([100, -104, 121, 50, 45], [5, 5, 5, 5, 3]) - 2
        np.testing.assert_array_equal(ids, [4, 4, 7, 0, 4])  # typical, typical, +15-30 %, below -30 %, typical

    def test_unknown_category(self):
        self.assertEqual(self.tok.category_ids(["lottery"])[0], UNK)

    def test_round_trip(self):
        again = EventTokenizer.from_dict(self.tok.to_dict())
        self.assertEqual(again.categories, self.tok.categories)
        self.assertEqual(again.n_amount, self.tok.n_amount)


class StoreTest(unittest.TestCase):
    def setUp(self):
        ledger = toy_ledger().sort_values(["profile_id", "date", "transaction_id"]).reset_index(drop=True)
        self.store = EventStore(ledger, EventTokenizer.fit(ledger["category"]))

    def test_window_holds_only_the_requested_months(self):
        window = self.store.window("P1", end_month=5, n_months=3)
        self.assertEqual(sorted(set(window["month"].tolist())), [3, 4, 5])

    def test_tokens_stop_at_the_as_of_date(self):
        tokens = self.store.tokens("P1", end_month=5, n_months=3)
        self.assertEqual(tokens.shape, (9, 5))
        self.assertEqual(sorted(set(tokens[:, 3].tolist())), [4, 5, 6])  # April to June

    def test_window_outside_the_ledger_is_rejected(self):
        with self.assertRaises(ValueError):
            self.store.window("P1", end_month=1, n_months=3)

    def test_aggregates_match_hand_computation(self):
        features = aggregate_features(self.store, ["P1", "P2"], end_month=11, n_months=12)
        self.assertAlmostEqual(features.loc["P2", "salary_or_support_mean_chf"], 1200.0)
        self.assertAlmostEqual(features.loc["P1", "net_mean_chf"], 5000 - 900 - 45)
        self.assertAlmostEqual(features.loc["P1", "groceries_per_month"], 1.0)
        self.assertAlmostEqual(features.loc["P1", "housing_rent_sd_chf"], 0.0)


class SplitTest(unittest.TestCase):
    def test_disjoint_complete_and_alexia_in_test(self):
        statuses = ["employed"] * 60 + ["student"] * 20 + ["retired"] * 20
        profiles = pd.DataFrame({"employment_status": statuses}, index=[f"P{i:05d}" for i in range(1, 101)])
        splits = split_profiles(profiles)
        ids = splits["train"] + splits["val"] + splits["test"]
        self.assertEqual(len(ids), 100)
        self.assertEqual(len(set(ids)), 100)
        self.assertIn(config.DEMO_PROFILE_ID, splits["test"])

    def test_adding_another_source_leaves_the_starter_kit_split_unchanged(self):
        statuses = ["employed"] * 60 + ["student"] * 20 + ["retired"] * 20
        starter = pd.DataFrame({"employment_status": statuses, "source_dataset": "starter_kit"},
                               index=[f"P{i:05d}" for i in range(1, 101)])
        other = pd.DataFrame({"employment_status": ["employed"] * 40 + ["retired"] * 10, "source_dataset": "pragmatiq"},
                             index=[f"PQ{i:05d}" for i in range(1, 51)])
        alone = split_by_source(starter)
        together = split_by_source(pd.concat([starter, other]))
        self.assertEqual(restrict(together, starter.index), alone)
        self.assertEqual(alone, split_profiles(starter))
        ids = together["train"] + together["val"] + together["test"]
        self.assertEqual(sorted(ids), sorted(starter.index.tolist() + other.index.tolist()))


class ModelTest(unittest.TestCase):
    def setUp(self):
        torch.manual_seed(0)
        self.model = PersonaEncoder(n_category=8, n_amount=23, n_recency=12, n_month=13, n_relative=11,
                                    d_model=16, n_heads=2, n_layers=1, d_ff=32, dropout=0.0)
        rng = np.random.default_rng(0)
        seqs = [np.stack([rng.integers(3, 8, n), rng.integers(2, 23, n), rng.integers(1, 12, n),
                          rng.integers(1, 13, n), rng.integers(2, 11, n)], axis=1) for n in (5, 9)]
        self.tokens, self.pad = pad_batch(seqs, max_events=320)

    def test_padding_content_does_not_change_the_embedding(self):
        self.model.eval()
        noisy = self.tokens.clone()
        noisy[0, 5:] = torch.tensor([3, 5, 2, 4, 6])  # sequence 0 has 5 events; the rest is padding
        torch.testing.assert_close(self.model.embed(self.tokens, self.pad), self.model.embed(noisy, self.pad))

    def test_masking(self):
        masked, targets = mask_events(self.tokens, self.pad, rate=0.3, category_prob=0.5,
                                      generator=torch.Generator().manual_seed(0))
        picked = targets[..., 1] != IGNORE
        hidden_category = targets[..., 0] != IGNORE
        self.assertTrue(bool(picked.any(dim=1).all()))  # at least one event per sequence
        self.assertFalse(bool(picked[self.pad].any()))  # padding is never a target
        self.assertTrue(bool((masked[..., 1][picked] == MASK).all()))
        self.assertTrue(bool((masked[..., 4][picked] == MASK).all()))  # relative amount hidden with the amount
        self.assertTrue(bool(((targets[..., 2] != IGNORE) == picked).all()))
        self.assertFalse(bool((hidden_category & ~picked).any()))

    def test_loss_falls_when_overfitting_one_batch(self):
        masked, targets = mask_events(self.tokens, self.pad, 0.5, 0.5, torch.Generator().manual_seed(0))
        opt = torch.optim.Adam(self.model.parameters(), lr=1e-2)
        losses = []
        for _ in range(80):
            loss = sum(self.model.mlm_losses(masked, self.pad, targets).values())
            opt.zero_grad()
            loss.backward()
            opt.step()
            losses.append(loss.item())
        self.assertLess(losses[-1], 0.5 * losses[0])

    def test_plan_literal_model_ignores_the_relative_token(self):
        torch.manual_seed(0)
        plan = PersonaEncoder(n_category=8, n_amount=23, n_recency=12, n_month=13,
                              d_model=16, n_heads=2, n_layers=1, d_ff=32, dropout=0.0).eval()
        changed = self.tokens.clone()
        changed[..., 4] = 2
        torch.testing.assert_close(plan.embed(self.tokens, self.pad), plan.embed(changed, self.pad))
        self.assertEqual(set(plan.heads()), {"category", "amount"})

    def test_empty_window_is_rejected(self):
        with self.assertRaises(ValueError):
            pad_batch([np.zeros((0, 5), dtype=np.int64)], max_events=10)


class InterpretableLayerTest(unittest.TestCase):
    prior = Prior(mean=650.0, within_var=32_000.0, between_var=6_000.0)

    def test_personal_share_grows_with_history(self):
        shares = [estimate_level(np.full(n, 700.0), self.prior)["personal_share"] for n in (3, 6, 12, 24)]
        self.assertTrue(all(a < b for a, b in zip(shares, shares[1:])))
        self.assertTrue(0 < shares[0] < shares[-1] < 1)

    def test_estimate_sits_between_own_mean_and_population(self):
        estimate = estimate_level(np.full(6, 900.0), self.prior)
        self.assertTrue(650.0 < estimate["value"] < 900.0)

    def test_no_differences_between_people_means_population_value(self):
        flat = Prior(mean=650.0, within_var=32_000.0, between_var=0.0)
        estimate = estimate_level(np.array([900.0, 950.0, 1000.0]), flat)
        self.assertEqual(estimate["personal_share"], 0.0)
        self.assertAlmostEqual(estimate["value"], 650.0)


if __name__ == "__main__":
    unittest.main()
