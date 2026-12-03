"""Peer groups and empirical-Bayes priors (plan 01 §4).

``build_peer_priors`` pre-computes, from the synthetic population, a Normal-Inverse-Gamma prior per
stream category and a Beta / log-normal prior per event category for every peer group
(``employment_status|age_band`` -> ``employment_status|*`` -> ``*|*``). The result is stored in
``modelling/config/peer_priors.json`` (CLI ``python -m fintwin.profile.build_peer_priors``).
"""

from __future__ import annotations

import functools
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from fintwin.profile.categorise import category_map
from fintwin.profile.ingest import ProfileInputs, list_profile_ids
from fintwin.profile.monthly import prepare_ledger
from fintwin.profile.posterior import NIG
from fintwin.profile.questionnaire import dataset_age
from fintwin.reference import catalog

AGE_BANDS = ("18-25", "26-35", "36-50", "51-65", "66+")
ALL = "*"
PEER_PRIORS_PATH = Path(__file__).resolve().parents[3] / "config" / "peer_priors.json"
FORMAT_VERSION = 1


def priors_config() -> dict[str, Any]:
    """``modelling/config/priors.json`` (top-level ``_`` keys removed; cached, do not mutate)."""
    return catalog.load_config_file("priors")


def age_band(age: int) -> str:
    """Age band of plan 01 §4.1 (ages below 18 belong to the first band)."""
    if age <= 25:
        return "18-25"
    if age <= 35:
        return "26-35"
    if age <= 50:
        return "36-50"
    if age <= 65:
        return "51-65"
    return "66+"


def group_key(status: str, band: str) -> str:
    """``employment_status|age_band`` (either part may be ``*``)."""
    return f"{status}|{band}"


def map_status(status: str) -> str:
    """Questionnaire status -> status used in ``Data/`` (``apprentice`` -> ``student``, status_fallback.json)."""
    return catalog.load_config_file("status_fallback").get(status, status)


# --------------------------------------------------------------------------------------------
# data classes
# --------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class StreamPrior:
    """NIG prior on the monthly CHF amount of a stream category."""

    mu0: float
    kappa0: float
    alpha0: float
    beta0: float
    n_peers: int
    source_group: str

    def nig(self) -> NIG:
        return NIG(self.mu0, self.kappa0, self.alpha0, self.beta0)


@dataclass(frozen=True)
class EventPrior:
    """Beta occurrence prior ``(a0, b0)`` and NIG prior on ``ln(size)`` of an event category."""

    rate: float
    a0: float
    b0: float
    size_mu0: float
    size_kappa0: float
    size_alpha0: float
    size_beta0: float
    n_eligible_months: int
    n_occurrences: int
    size_source: str  # "group" or "population" or "default"

    def size_nig(self) -> NIG:
        return NIG(self.size_mu0, self.size_kappa0, self.size_alpha0, self.size_beta0)


@dataclass(frozen=True)
class PeerGroupPriors:
    key: str
    employment_status: str
    age_band: str
    size: int
    streams: dict[str, StreamPrior] = field(default_factory=dict)
    events: dict[str, EventPrior] = field(default_factory=dict)


@dataclass(frozen=True)
class PeerPriors:
    """All peer groups with their priors, the event seasonality and how they were built."""

    meta: dict[str, Any]
    seasonality: dict[str, dict[str, Any]]
    groups: dict[str, PeerGroupPriors]

    def eligible_months(self, category: str) -> tuple[int, ...]:
        """Calendar months (1-12) in which the event ``category`` can occur (all 12 if unknown)."""
        entry = self.seasonality.get(category)
        return tuple(entry["eligible_months"]) if entry else tuple(range(1, 13))

    def select(self, status: str, age: int) -> tuple[PeerGroupPriors, str]:
        """Peer group of a person and the fallback level (``cell`` | ``status`` | ``all``), plan 01 §4.1."""
        status = map_status(status)
        for key, level in ((group_key(status, age_band(age)), "cell"), (group_key(status, ALL), "status")):
            if key in self.groups:
                return self.groups[key], level
        return self.groups[group_key(ALL, ALL)], "all"

    def to_json(self) -> dict[str, Any]:
        return {"meta": self.meta, "seasonality": self.seasonality,
                "groups": {k: _group_to_json(g) for k, g in sorted(self.groups.items())}}

    @classmethod
    def from_json(cls, doc: dict[str, Any]) -> PeerPriors:
        groups = {}
        for key, g in doc["groups"].items():
            groups[key] = PeerGroupPriors(
                key=key, employment_status=g["employment_status"], age_band=g["age_band"], size=g["size"],
                streams={c: StreamPrior(**v) for c, v in g["streams"].items()},
                events={c: EventPrior(**v) for c, v in g["events"].items()})
        return cls(meta=doc["meta"], seasonality=doc["seasonality"], groups=groups)


def _group_to_json(g: PeerGroupPriors) -> dict[str, Any]:
    return {"employment_status": g.employment_status, "age_band": g.age_band, "size": g.size,
            "streams": {c: asdict(v) for c, v in sorted(g.streams.items())},
            "events": {c: asdict(v) for c, v in sorted(g.events.items())}}


@functools.lru_cache(maxsize=4)
def _load(path: str) -> PeerPriors:
    with open(path, encoding="utf-8") as fh:
        return PeerPriors.from_json(json.load(fh))


def load_peer_priors(path: str | Path | None = None) -> PeerPriors:
    """``modelling/config/peer_priors.json`` (cached)."""
    return _load(str(Path(path) if path else PEER_PRIORS_PATH))


# --------------------------------------------------------------------------------------------
# peer features
# --------------------------------------------------------------------------------------------

@dataclass
class _Peer:
    status: str
    age: int
    calendar: np.ndarray  # calendar month (1-12) of each complete month
    values: dict[str, np.ndarray]  # model category -> monthly amount

    @property
    def n(self) -> int:
        return int(self.calendar.size)


def _peer(profile_id: str, history_end_month: str | None, data_path: str | Path | None) -> _Peer:
    inputs = ProfileInputs.from_dataset(profile_id, data_path=data_path)
    cfg = priors_config()["complete_month"]
    prepared = prepare_ledger(inputs.transactions, inputs.as_of_date, history_end_month,
                              cfg["first_day_max"], cfg["last_day_min"])
    monthly = prepared.monthly
    as_of_month = monthly.as_of_month or (inputs.as_of_date or "")[:7]
    calendar = np.array([int(m[5:]) for m in monthly.months], dtype=int)
    values = {c.model_category: monthly.values.get(c.model_category, np.zeros(monthly.n))
              for c in category_map()}
    status = map_status(inputs.dataset.profile["employment_status"])
    return _Peer(status, dataset_age(inputs.dataset.profile, as_of_month), calendar, values)


# --------------------------------------------------------------------------------------------
# prior construction
# --------------------------------------------------------------------------------------------

def stream_prior(rows: list[tuple[float, float, int]], source_group: str) -> StreamPrior:
    """NIG prior of plan 01 §4.2 from peer rows ``(mean, variance ddof=1, months)``."""
    cfg = priors_config()
    structure = cfg["peer_structure"]
    m = np.array([r[0] for r in rows])
    v = np.array([r[1] for r in rows])
    n = np.array([r[2] for r in rows], dtype=float)
    mu0 = float(np.median(m))
    within = max(float(np.median(v)), cfg["min_within_variance_chf2"]["value"])
    var_m = float(np.var(m, ddof=1)) if m.size > 1 else 0.0
    between = max(var_m - float(np.mean(v / n)), (structure["between_floor_rel"] * max(mu0, 1.0)) ** 2)
    kappa0 = float(np.clip(within / between, structure["kappa0_min"], structure["kappa0_max"]))
    alpha0 = float(cfg["prior_alpha0"]["value"])
    return StreamPrior(mu0, kappa0, alpha0, within * (alpha0 - 1.0), len(rows), source_group)


def default_stream_prior() -> StreamPrior:
    """Weak prior for a category without peers (plan 01 §3.2 unknown categories, ``unknown_category``)."""
    cfg = priors_config()
    unknown = cfg["unknown_category"]
    alpha0 = float(cfg["prior_alpha0"]["value"])
    return StreamPrior(unknown["stream_mu0"], unknown["stream_kappa0"], alpha0,
                       (alpha0 - 1.0) * unknown["typical_sd_chf"] ** 2, 0, "default")


def default_event_prior(eligible: int = 12) -> EventPrior:
    """Weak prior for an event category without peers."""
    cfg = priors_config()
    unknown, size = cfg["unknown_category"], cfg["event_size_prior"]
    return EventPrior(
        rate=unknown["event_a0"] / (unknown["event_a0"] + unknown["event_b0"]), a0=unknown["event_a0"],
        b0=unknown["event_b0"], size_mu0=size["default_mu0"], size_kappa0=unknown["event_size_kappa0"],
        size_alpha0=size["alpha0"], size_beta0=size["default_var_z"] * size["beta_per_var"],
        n_eligible_months=0, n_occurrences=0, size_source="default")


def _seasonality(peers: list[_Peer]) -> dict[str, dict[str, Any]]:
    cfg = priors_config()["seasonality"]
    out: dict[str, dict[str, Any]] = {}
    for spec in category_map():
        if spec.model != "event":
            continue
        counts = np.zeros(12)
        for p in peers:
            occurred = p.values[spec.model_category] > 0
            counts += np.bincount(p.calendar[occurred] - 1, minlength=12) if occurred.any() else 0
        total = counts.sum()
        share = counts / total if total > 0 else np.full(12, 1 / 12)
        top = np.sort(share)[::-1][: cfg["top_months"]].sum()
        if total > 0 and top >= cfg["concentration"]:
            months = [int(i + 1) for i in np.nonzero(share >= cfg["min_share"])[0]]
        else:
            months = list(range(1, 13))
        out[spec.model_category] = {"eligible_months": months, "n_occurrences": int(total),
                                    "share_by_month": [float(x) for x in share]}
    return out


def _size_prior(z: np.ndarray, population_z: np.ndarray) -> tuple[float, float, str]:
    cfg = priors_config()["event_size_prior"]
    source = "group"
    if z.size < cfg["min_occurrences"]:
        z, source = population_z, "population"
    if z.size < 2:
        return cfg["default_mu0"], cfg["default_var_z"], "default"
    return float(z.mean()), max(float(z.var(ddof=1)), cfg["min_var_z"]), source


def _event_prior(peers: list[_Peer], category: str, eligible: tuple[int, ...],
                 population_z: np.ndarray) -> EventPrior:
    cfg = priors_config()
    s = float(cfg["event_prior_strength"]["value"])
    size_cfg = cfg["event_size_prior"]
    n_el = k = 0
    logs: list[np.ndarray] = []
    for p in peers:
        mask = np.isin(p.calendar, eligible)
        occurred = mask & (p.values[category] > 0)
        n_el += int(mask.sum())
        k += int(occurred.sum())
        logs.append(np.log(p.values[category][occurred]))
    rate = k / n_el if n_el else 0.0
    z = np.concatenate(logs) if logs else np.zeros(0)
    mu0, var_z, source = _size_prior(z, population_z)
    return EventPrior(
        rate=rate, a0=rate * s + 0.5, b0=(1.0 - rate) * s + 0.5, size_mu0=mu0, size_kappa0=float(size_cfg["kappa0"]),
        size_alpha0=float(size_cfg["alpha0"]), size_beta0=var_z * size_cfg["beta_per_var"], n_eligible_months=n_el,
        n_occurrences=k, size_source=source)


def _stream_rows(peers: list[_Peer], category: str, min_months: int) -> list[tuple[float, float, int]]:
    rows = []
    for p in peers:
        x = p.values[category]
        if p.n >= min_months and x.sum() > 0:
            rows.append((float(x.mean()), float(x.var(ddof=1)), p.n))
    return rows


def _group_priors(key: str, status: str, band: str, peers: list[_Peer], everyone: list[_Peer],
                  seasonality: dict[str, dict[str, Any]], population_z: dict[str, np.ndarray],
                  population_rows: dict[str, list[tuple[float, float, int]]]) -> PeerGroupPriors:
    structure = priors_config()["peer_structure"]
    streams: dict[str, StreamPrior] = {}
    events: dict[str, EventPrior] = {}
    for spec in category_map():
        cat = spec.model_category
        if spec.model == "stream":
            rows = _stream_rows(peers, cat, structure["min_peer_months"])
            source = key
            if len(rows) < structure["min_peers_with_category"]:
                rows, source = population_rows[cat], group_key(ALL, ALL)
            if rows:
                streams[cat] = stream_prior(rows, source)
        else:
            events[cat] = _event_prior(peers, cat, tuple(seasonality[cat]["eligible_months"]), population_z[cat])
    return PeerGroupPriors(key, status, band, len(peers), streams, events)


def build_peer_priors(profile_ids: list[str] | None = None, history_end_month: str | None = None,
                      exclude: tuple[str, ...] | list[str] = (), data_path: str | Path | None = None) -> PeerPriors:
    """Peer priors from the synthetic population (plan 01 §4, §9).

    ``profile_ids`` restricts the population (default: all), ``history_end_month`` ignores later
    transactions, ``exclude`` removes profiles (leave-one-out for the calibration backtest, plan 06 §6).
    """
    structure = priors_config()["peer_structure"]
    ids = [p for p in (profile_ids if profile_ids is not None else list_profile_ids(data_path)) if p not in set(exclude)]
    peers = [_peer(pid, history_end_month, data_path) for pid in sorted(ids)]
    seasonality = _seasonality(peers)
    population_z = {c: np.concatenate([np.log(p.values[c][np.isin(p.calendar, seasonality[c]["eligible_months"])
                                                          & (p.values[c] > 0)]) for p in peers] or [np.zeros(0)])
                    for c in seasonality}
    population_rows = {s.model_category: _stream_rows(peers, s.model_category, structure["min_peer_months"])
                       for s in category_map() if s.model == "stream"}
    groups: dict[str, PeerGroupPriors] = {}
    cells: dict[tuple[str, str], list[_Peer]] = {}
    for p in peers:
        cells.setdefault((p.status, age_band(p.age)), []).append(p)
        cells.setdefault((p.status, ALL), []).append(p)
    cells[(ALL, ALL)] = peers
    for (status, band), members in sorted(cells.items()):
        if len(members) >= structure["min_cell_size"] or (status, band) == (ALL, ALL):
            key = group_key(status, band)
            groups[key] = _group_priors(key, status, band, members, peers, seasonality, population_z, population_rows)
    meta = {"format_version": FORMAT_VERSION, "n_profiles": len(peers), "history_end_month": history_end_month,
            "excluded": sorted(exclude), "prior_alpha0": priors_config()["prior_alpha0"]["value"],
            "event_prior_strength": priors_config()["event_prior_strength"]["value"],
            "categories": [s.model_category for s in category_map()]}
    return PeerPriors(meta=meta, seasonality=seasonality, groups=groups)


def write_peer_priors(priors: PeerPriors, path: str | Path = PEER_PRIORS_PATH) -> Path:
    """Write ``priors`` as JSON (sorted keys, deterministic)."""
    target = Path(path)
    target.write_text(json.dumps(priors.to_json(), indent=1, sort_keys=True) + "\n", encoding="utf-8")
    _load.cache_clear()
    return target


__all__ = ["AGE_BANDS", "PeerPriors", "PeerGroupPriors", "StreamPrior", "EventPrior", "build_peer_priors",
           "load_peer_priors", "write_peer_priors", "age_band", "group_key", "map_status", "stream_prior",
           "default_stream_prior", "default_event_prior", "priors_config"]
