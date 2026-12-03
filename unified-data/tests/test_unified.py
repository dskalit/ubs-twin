"""Fast checks on toy data; no generated files needed.

    python -m unittest discover -s tests      (or: python -m pytest tests)
"""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from unified import from_pragmatiq as fp  # noqa: E402
from unified import impute, schema, validate  # noqa: E402

# Every merchant category code in pragmatiq's catalogue (pragmatiq/data/synthetic/world.py).
PRAGMATIQ_MCC_CATALOG = ("5411", "5812", "5814", "5541", "4111", "4121", "4511", "7011", "5969", "5732", "5651",
                         "5912", "4814", "4900", "5815", "5816", "7995", "6011", "5944", "7997", "5942", "8011")


def raw_tx(rows):
    frame = pd.DataFrame(rows, columns=["user_id", "ts", "amount", "currency", "mcc", "merchant", "txn_type"])
    frame["ts"] = pd.to_datetime(frame["ts"])
    return frame


class MappingTest(unittest.TestCase):
    def test_every_catalog_code_maps_to_one_of_our_categories(self):
        self.assertEqual(set(PRAGMATIQ_MCC_CATALOG), set(fp.MCC_TO_CATEGORY))
        mapped = set(fp.MCC_TO_CATEGORY.values()) | set(fp.TRANSFER_MERCHANT_TO_CATEGORY.values())
        self.assertTrue(mapped <= set(schema.CATEGORIES))

    def test_signs_currency_and_dropped_types(self):
        tx = fp.categorise(raw_tx([
            ("u_1", "2025-01-25", 2500.0, "GBP", "0000", "EMPLOYER PAYROLL", "credit_transfer"),
            ("u_1", "2025-01-01", 900.0, "GBP", "0000", "LANDLORD STANDING ORDER", "standing_order"),
            ("u_1", "2025-01-03", 11.70, "EUR", "5411", "CARREFOUR", "card_payment"),
            ("u_1", "2025-01-04", 50.0, "GBP", "4829", "P2P TRANSFER", "p2p_out"),
        ]))
        self.assertEqual(tx["category"].tolist(), ["salary_or_support", "housing_rent", "groceries"])
        np.testing.assert_allclose(tx["amount_gbp"], [2500.0, -900.0, -10.0])

    def test_unknown_values_are_rejected(self):
        with self.assertRaises(ValueError):
            fp.categorise(raw_tx([("u_1", "2025-01-03", 5.0, "GBP", "9999", "NEW SHOP", "card_payment")]))
        with self.assertRaises(ValueError):
            fp.categorise(raw_tx([("u_1", "2025-01-03", 5.0, "GBP", "5411", "SHOP", "chargeback")]))
        with self.assertRaises(ValueError):
            fp.categorise(raw_tx([("u_1", "2025-01-03", 5.0, "GBP", "0000", "ACCOUNT TOP-UP", "credit_transfer")]))

    def test_profile_ids(self):
        self.assertEqual(fp.profile_id("u_00000123"), "PQ00123")


class EverydayUserTest(unittest.TestCase):
    def setUp(self):
        months = pd.date_range("2025-01-01", "2026-12-01", freq="MS")
        rows = []

        def person(uid, card_per_month, income_months):
            for i, m in enumerate(months):
                if i in income_months:
                    rows.append((uid, m + pd.Timedelta(days=24), 2000.0, "GBP", "0000", "EMPLOYER PAYROLL",
                                 "credit_transfer"))
                for d in range(card_per_month[i]):
                    rows.append((uid, m + pd.Timedelta(days=d), 20.0, "GBP", "5411", "SHOP", "card_payment"))

        every = range(24)
        person("u_1", [10] * 24, every)                         # everyday account
        person("u_2", [10] * 24, range(18))                     # income stops: churned
        person("u_3", [10] * 10 + [1, 1] + [10] * 12, every)    # two near-empty months: secondary card
        person("u_4", [10] * 10 + [1] + [10] * 13, every)       # one quiet month is fine
        person("u_5", [10] * 24, every)                         # opened inside the window
        self.tx = raw_tx(rows)
        self.profiles = pd.DataFrame({"user_id": ["u_1", "u_2", "u_3", "u_4", "u_5"],
                                      "account_opened": pd.to_datetime(["2024-01-01"] * 4 + ["2025-03-01"])})

    def test_filter(self):
        kept = fp.everyday_users(self.tx, self.profiles)
        self.assertEqual(sorted(kept), ["u_1", "u_4"])


def starter_tables():
    profiles = pd.DataFrame({
        "profile_id": ["P00001", "P00002", "P00003"], "source_dataset": schema.SOURCE_STARTER_KIT,
        "age_at_start": [30, 35, 70], "canton": ["ZH", "GE", "TI"],
        "employment_status": ["employed", "employed", "retired"],
        "household_type": ["single", "couple", "couple"], "opening_cash_chf": [10_000.0, 20_000.0, 50_000.0],
        "as_of_date": "2025-01-01", "imputed_columns": "", "imputation_donor": ""})
    dates = pd.date_range("2025-01-01", periods=24, freq="MS") + pd.Timedelta(days=2)
    tx = []
    for pid, salary in (("P00001", 6000.0), ("P00002", 9000.0), ("P00003", 3000.0)):
        for i, d in enumerate(dates):
            day = d.strftime("%Y-%m-%d")
            tx += [(f"T-{pid}-{d:%Y%m}-0001", pid, day, "salary_or_support", salary, False),
                   (f"T-{pid}-{d:%Y%m}-0002", pid, day, "health_insurance", -370.0 - i, False)]
    transactions = pd.DataFrame(tx, columns=schema.columns("transactions"))
    goals = pd.DataFrame([("G-P00002-01", "P00002", "Emergency savings", 10_000.0, "2029-12-31", "high", False)],
                         columns=schema.columns("goals"))
    assets = pd.DataFrame([(f"AS-{p}-CASH", p, "cash", c, False) for p, c in
                           zip(profiles["profile_id"], profiles["opening_cash_chf"])]
                          + [("AS-P00002-INV", "P00002", "investment_portfolio", 5_000.0, False)],
                          columns=schema.columns("assets"))
    liabilities = pd.DataFrame([("L-P00001-01", "P00001", "personal_loan", 20_000.0, 0.05, False)],
                               columns=schema.columns("liabilities"))
    return {"profiles": profiles, "transactions": transactions, "goals": goals,
            "assets": assets, "liabilities": liabilities}


class ImputeTest(unittest.TestCase):
    def setUp(self):
        self.starter = starter_tables()
        donors = self.starter["profiles"].set_index("profile_id")[["employment_status", "household_type", "age_at_start"]]
        donors["income"] = [6000.0, 9000.0, 3000.0]
        self.donors = donors

    def test_donor_matches_employment_and_household(self):
        recipients = pd.DataFrame({"employment_status": ["employed", "employed", "retired"],
                                   "marital": ["married", "single", "married"],
                                   "age_at_start": [33, 33, 80], "income": [8500.0, 8500.0, 2000.0]},
                                  index=["PQ00001", "PQ00002", "PQ00003"])
        chosen = impute.choose_donors(recipients, self.donors, np.random.default_rng(0))
        self.assertEqual(chosen.to_dict(), {"PQ00001": "P00002", "PQ00002": "P00001", "PQ00003": "P00003"})

    def test_no_donor_with_that_status_is_an_error(self):
        recipients = pd.DataFrame({"employment_status": ["student"], "marital": ["single"],
                                   "age_at_start": [20], "income": [900.0]}, index=["PQ00001"])
        with self.assertRaises(ValueError):
            impute.choose_donors(recipients, self.donors, np.random.default_rng(0))

    def test_fill_copies_from_the_donor_and_flags_it(self):
        people = pd.DataFrame({"employment_status": ["employed"], "age_at_start": [33]}, index=["PQ00001"])
        donors = pd.Series({"PQ00001": "P00002"})
        ratio = pd.Series({"PQ00001": 1.5})
        out = impute.fill_from_donors(people, donors, ratio, self.starter)
        profile = out["profiles"].iloc[0]
        self.assertEqual((profile["canton"], profile["household_type"]), ("GE", "couple"))
        self.assertAlmostEqual(profile["opening_cash_chf"], 30_000.0)
        self.assertEqual(profile["imputation_donor"], "P00002")
        self.assertAlmostEqual(out["goals"]["target_amount_chf"].iloc[0], 15_000.0)
        self.assertEqual(out["goals"]["goal_id"].iloc[0], "G-PQ00001-01")
        assets = out["assets"].set_index("asset_type")["value_chf"]
        self.assertAlmostEqual(assets["cash"], 30_000.0)
        self.assertAlmostEqual(assets["investment_portfolio"], 7_500.0)
        self.assertTrue(out["liabilities"].empty)  # the donor has no loan
        self.assertEqual(len(out["premiums"]), 24)
        self.assertTrue(out["premiums"]["imputed"].all())
        self.assertTrue((out["premiums"]["amount_chf"] < 0).all())

    def test_income_ratio_is_bounded(self):
        ratio = impute.income_ratio(pd.Series([100.0, 50_000.0, 6_000.0]), pd.Series([6_000.0, 6_000.0, 6_000.0]))
        np.testing.assert_allclose(ratio, [0.5, 2.0, 1.0])

    def test_transaction_ids(self):
        tx = pd.DataFrame({"profile_id": ["PQ00001"] * 3, "date": ["2025-01-02", "2025-01-09", "2025-02-01"]})
        self.assertEqual(impute.assign_transaction_ids(tx).tolist(),
                         ["T-PQ00001-202501-0001", "T-PQ00001-202501-0002", "T-PQ00001-202502-0001"])


class ValidateTest(unittest.TestCase):
    def test_valid_tables_pass(self):
        self.assertEqual(validate.check(starter_tables()), [])

    def test_broken_tables_are_reported(self):
        cases = {
            "sign": lambda t: t["transactions"].loc.__setitem__((0, "amount_chf"), -1.0),
            "category": lambda t: t["transactions"].loc.__setitem__((1, "category"), "crypto"),
            "orphan": lambda t: t["goals"].loc.__setitem__((0, "profile_id"), "P09999"),
            "cash": lambda t: t["profiles"].loc.__setitem__((0, "opening_cash_chf"), 1.0),
            "canton": lambda t: t["profiles"].loc.__setitem__((0, "canton"), "XX"),
        }
        for name, breaks in cases.items():
            with self.subTest(name):
                tables = starter_tables()
                breaks(tables)
                self.assertTrue(validate.check(tables), f"{name} was not caught")


if __name__ == "__main__":
    unittest.main()
