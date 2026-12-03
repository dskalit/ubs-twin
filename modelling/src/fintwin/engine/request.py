"""Parse and validate a ScenarioRequest and enumerate its branches (plan 03 §3)."""

from __future__ import annotations

import functools
import json
import re
from dataclasses import dataclass, replace
from typing import Any

from jsonschema import Draft202012Validator

from fintwin.engine.config import load_engine_config
from fintwin.engine.errors import RequestError
from fintwin.engine.months import add_months, months_between
from fintwin.events.base import EventSpec, ValidationContext, event_catalog, validate_params
from fintwin.profile.models import Profile
from fintwin.reference import catalog

ID_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
BASELINE_ID = "baseline"
DEFAULT_QUANTILES = (5, 25, 50, 75, 95)
BALANCES = ("cash", "investments", "debt", "net_worth", "liquid")  # balance series of a result, in output order


@dataclass(frozen=True)
class Options:
    output_resolution: str = "month"
    quantiles: tuple[int, ...] = DEFAULT_QUANTILES
    include_expected_path: bool = True
    include_uncertainty_breakdown: bool = True
    include_value_of_information: bool = True
    compare_to: str | None = None  # branch id every branch is also compared with (request 1.1.0, plan 09 §7.3)
    balances: tuple[str, ...] = BALANCES  # balance series in the result (request 1.1.0, plan 09 §7.4)


@dataclass(frozen=True)
class Node:
    id: str
    label: str
    events: tuple[EventSpec, ...]
    children: tuple[Node, ...]


@dataclass(frozen=True)
class ScenarioRequest:
    """A validated request. ``tree`` events carry normalised parameters."""

    profile_id: str
    start_month: str
    horizon_months: int
    n_paths: int
    seed: int
    options: Options
    tree: Node
    request_id: str | None = None

    def with_n_paths(self, n_paths: int) -> ScenarioRequest:
        return replace(self, n_paths=n_paths)


@dataclass(frozen=True)
class Branch:
    """A root-to-leaf path (or the baseline: no events). ``events`` are sorted by start month."""

    branch_id: str
    label_path: tuple[str, ...]
    node_ids: tuple[str, ...]
    events: tuple[EventSpec, ...]
    warnings: tuple[tuple[str, str], ...] = ()

    @property
    def is_baseline(self) -> bool:
        return self.branch_id == BASELINE_ID


@functools.lru_cache(maxsize=1)
def _schema(path: str) -> Draft202012Validator:
    with open(path, encoding="utf-8") as fh:
        return Draft202012Validator(json.load(fh))


def _schema_errors(doc: Any) -> None:
    validator = _schema(str(catalog.repo_root() / "contracts" / "scenario-request.schema.json"))
    errors = sorted(validator.iter_errors(doc), key=lambda e: [str(p) for p in e.absolute_path])
    if errors:
        err = errors[0]
        path = list(err.absolute_path)
        where = "/".join(str(p) for p in path) or "request"
        if err.validator == "maxItems" and path and path[-1] in ("children", "events"):
            parent = doc
            for part in path[:-1]:
                parent = parent[part]
            what = "children (branches)" if path[-1] == "children" else "events"
            raise RequestError(f"node '{parent.get('id', '?')}' has {len(err.instance)} {what}; at most "
                               f"{err.validator_value} are allowed", "TOO_MANY_BRANCHES")
        message = err.message if len(err.message) <= 200 else err.message[:200] + "…"
        raise RequestError(f"invalid request at {where}: {message}", "INVALID_REQUEST")


def parse_request(doc: dict[str, Any], profile: Profile) -> ScenarioRequest:
    """Validate ``doc`` against the contract and the plan 03 §3 rules; returns the normalised request.

    Raises :class:`RequestError` (HTTP 422) naming the node/event at fault.
    """
    cfg = load_engine_config()
    _schema_errors(doc)
    if doc["profile_id"] != profile.profile_id:
        raise RequestError(f"request is for profile {doc['profile_id']} but profile {profile.profile_id} "
                           "was given", "INVALID_REQUEST")
    n_paths = int(doc.get("n_paths", cfg["default_n_paths"]))
    if n_paths > cfg["max_n_paths"]:
        raise RequestError(f"n_paths {n_paths} exceeds the maximum {cfg['max_n_paths']}", "INVALID_REQUEST")
    horizon = int(doc.get("horizon_months", cfg["default_horizon_months"]))
    start_month = doc.get("start_month") or add_months(profile.as_of_month, 1)
    if months_between(profile.as_of_month, start_month) < 1:
        raise RequestError(f"start_month {start_month} must be after the profile's as_of_month "
                           f"{profile.as_of_month}", "START_BEFORE_PROFILE")
    opts = doc.get("options", {})
    options = Options(
        output_resolution=opts.get("output_resolution", "month"),
        quantiles=tuple(opts.get("quantiles", DEFAULT_QUANTILES)),
        include_expected_path=opts.get("include_expected_path", True),
        include_uncertainty_breakdown=opts.get("include_uncertainty_breakdown", True),
        include_value_of_information=opts.get("include_value_of_information", True),
        compare_to=opts.get("compare_to"),
        balances=tuple(b for b in BALANCES if b in opts.get("balances", BALANCES)),  # canonical order
    )
    ids: dict[str, set[str]] = {"node": set(), "event": set()}
    categories = [c.category for c in profile.categories]
    tree = _parse_node(doc["tree"], horizon, ids, categories, profile, start_month)
    request = ScenarioRequest(
        profile_id=profile.profile_id, request_id=doc.get("request_id"), start_month=start_month,
        horizon_months=horizon, n_paths=n_paths, seed=int(doc.get("seed", 0)), options=options, tree=tree,
    )
    branches = enumerate_branches(request)  # validates the branch and event limits
    if options.compare_to is not None and options.compare_to not in {b.branch_id for b in branches}:
        raise RequestError(f"invalid parameter 'options.compare_to': '{options.compare_to}' is not a branch of this "
                           "request (use 'baseline' or the node ids of a branch joined by '/')", "INVALID_REQUEST")
    return request


def _parse_node(raw: dict, horizon: int, ids: dict[str, set[str]], categories: list[str],
                profile: Profile, start_month: str) -> Node:
    from fintwin.events.registry import get_template  # local import: registry imports the templates

    node_id = raw["id"]
    if node_id == BASELINE_ID:
        raise RequestError(f"node id '{BASELINE_ID}' is reserved for the baseline", "INVALID_REQUEST")
    if node_id in ids["node"]:
        raise RequestError(f"duplicate node id '{node_id}'", "INVALID_REQUEST")
    ids["node"].add(node_id)
    events = []
    for ev in raw["events"]:
        where = f"node '{node_id}', event '{ev['id']}'"
        if ev["id"] in ids["event"]:
            raise RequestError(f"{where}: duplicate event id", "INVALID_REQUEST")
        ids["event"].add(ev["id"])
        if ev["start_month_offset"] >= horizon:
            raise RequestError(f"{where}: start_month_offset {ev['start_month_offset']} is outside the horizon "
                               f"(0 to {horizon - 1})", "INVALID_REQUEST")
        template = get_template(ev["template"])
        params = validate_params(ev["template"], ev.get("params", {}), where, categories)
        params = template.validate(params, ValidationContext(profile, start_month, horizon, where))
        events.append(EventSpec(ev["id"], ev["template"], ev.get("label") or template_label(ev["template"]),
                                ev["start_month_offset"], params))
    children = tuple(_parse_node(c, horizon, ids, categories, profile, start_month) for c in raw["children"])
    return Node(node_id, raw["label"], tuple(events), children)


def template_label(template_id: str) -> str:
    return event_catalog()[template_id]["label"]


def enumerate_branches(request: ScenarioRequest) -> list[Branch]:
    """The baseline first, then one branch per leaf of the tree (depth first, children in order).

    Events of a branch = all events of the nodes on the path, stable-sorted by start month (ties: order of
    appearance from root to leaf). A tree with an event-less root without children is the baseline and is
    not repeated. Warning ``CHILD_STARTS_BEFORE_PARENT`` when a child's first event starts before its
    parent's last event.
    """
    cfg = load_engine_config()
    branches: list[Branch] = [Branch(BASELINE_ID, ("Baseline",), (), ())]
    root = request.tree
    if not root.events and not root.children:
        return branches
    leaves: list[Branch] = []

    def walk(node: Node, path: list[Node], warns: tuple[tuple[str, str], ...]) -> None:
        path = [*path, node]
        if path[:-1]:
            parent = path[-2]
            if parent.events and node.events:
                last_parent = max(e.start_t for e in parent.events)
                first_child = min(e.start_t for e in node.events)
                if first_child < last_parent:
                    warns = (*warns, ("CHILD_STARTS_BEFORE_PARENT",
                                      f"node '{node.id}' starts (month {first_child}) before its parent "
                                      f"'{parent.id}' has finished its events (month {last_parent})"))
        if not node.children:
            events = tuple(sorted((e for n in path for e in n.events), key=lambda e: e.start_t))
            if len(events) > cfg["max_events_per_branch"]:
                raise RequestError(f"branch '{'/'.join(n.id for n in path)}' has {len(events)} events; "
                                   f"at most {cfg['max_events_per_branch']} are allowed", "TOO_MANY_BRANCHES")
            leaves.append(Branch("/".join(n.id for n in path), tuple(n.label for n in path),
                                 tuple(n.id for n in path), events, tuple(sorted(set(warns)))))
            return
        for child in node.children:
            walk(child, path, warns)

    walk(root, [], ())
    if len(leaves) > cfg["max_branches"]:
        raise RequestError(f"the tree has {len(leaves)} branches; at most {cfg['max_branches']} are allowed",
                           "TOO_MANY_BRANCHES")
    return branches + leaves
