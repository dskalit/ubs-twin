#!/usr/bin/env python3
"""Run the persona encoder end to end, or one step at a time.

    python run_pipeline.py                        # starter kit: inspect, pretrain, evaluate, export
    python run_pipeline.py pretrain --epochs 3    # a single step
    python run_pipeline.py export --profile P00004
    python run_pipeline.py --data combined        # starter kit + pragmatiq: pretrain, evaluate, compare, export

--data starter reads ../Data and writes outputs/. --data combined reads
../unified-data/output (build it first, see ../unified-data/README.md) and writes
outputs/combined/. Its evaluation is reported per source, and `compare` sets the new
encoder against the starter-kit-only one in outputs/encoder.pt on the same test people.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, replace
from pathlib import Path

import torch

from persona_encoder import config
from persona_encoder.data import (EventStore, load_ledger, load_profiles, profile_sources, restrict,
                                  split_by_source)
from persona_encoder.evaluate import (cold_start_check, compare_encoders, embedding_checks, probe_comparison,
                                      render_comparison, render_results, where_the_signal_goes)
from persona_encoder.export import build_profile_document
from persona_encoder.facts import data_facts
from persona_encoder.tokenizer import EventTokenizer
from persona_encoder.train import build_model, pick_device, pretrain

DATASETS = {"starter": (config.DATA_DIR, config.OUTPUT_DIR),
            "combined": (config.COMBINED_DATA_DIR, config.COMBINED_OUTPUT_DIR)}
STEPS = ("inspect", "pretrain", "evaluate", "compare", "export")
DEFAULT_STEPS = {"starter": ("inspect", "pretrain", "evaluate", "export"),
                 "combined": ("pretrain", "evaluate", "compare", "export")}
BASELINE_NAME, COMBINED_NAME = "starter kit only", "starter kit + pragmatiq"


def suffix(source: str) -> str:
    """Primary-source results keep the plain file names (evaluation.json, results.md)."""
    return "" if source == config.PRIMARY_SOURCE else f"_{source}"


def load_encoder(checkpoint: Path, device):
    if not checkpoint.exists():
        raise SystemExit(f"no trained encoder at {checkpoint}: run the pretrain step first")
    state = torch.load(checkpoint, map_location="cpu", weights_only=True)
    tokenizer = EventTokenizer.from_dict(state["tokenizer"])
    mcfg = config.ModelConfig(**state["model_config"])
    model = build_model(tokenizer, mcfg)
    model.load_state_dict(state["model_state"])
    return model.to(device).eval(), mcfg, tokenizer, state["splits"], config.TrainConfig(**state["train_config"])


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", nargs="?", default="all", choices=("all", *STEPS))
    parser.add_argument("--data", default="starter", choices=DATASETS, help="starter (default) or combined")
    parser.add_argument("--device", default="auto", help="auto, cpu, mps or cuda (default: auto)")
    parser.add_argument("--epochs", type=int, help="override the maximum number of pretraining epochs")
    parser.add_argument("--profile", default=config.DEMO_PROFILE_ID, help="profile to export (default: Alexia)")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(line_buffering=True)  # show progress live even when output goes to a file

    data_dir, out = DATASETS[args.data]
    checkpoint = out / "encoder.pt"

    def write_json(name: str, payload) -> None:
        (out / name).write_text(json.dumps(payload, indent=2, default=float) + "\n")
        print(f"  wrote {(out / name).relative_to(config.PROJECT_DIR)}")

    def write_text(name: str, text: str) -> None:
        (out / name).write_text(text)
        print(f"  wrote {(out / name).relative_to(config.PROJECT_DIR)}")

    def read_json(name: str):
        if not (out / name).exists():
            raise SystemExit(f"{(out / name).relative_to(config.PROJECT_DIR)} is missing: run the step that writes it first")
        return json.loads((out / name).read_text())

    started = time.time()
    out.mkdir(parents=True, exist_ok=True)
    device = pick_device(args.device)
    steps = DEFAULT_STEPS[args.data] if args.step == "all" else (args.step,)
    if "compare" in steps and args.data != "combined":
        raise SystemExit("compare sets the combined encoder against the starter-kit one: use --data combined")
    print(f"device {device}; loading {args.data} data from {data_dir}")
    ledger, profiles = load_ledger(data_dir), load_profiles(data_dir)
    sources = profile_sources(profiles)
    order = sorted(sources.unique(), key=lambda s: (s != config.PRIMARY_SOURCE, s))
    ids_of = {s: sources.index[sources == s] for s in order}
    print("  profiles: " + ", ".join(f"{s} {len(ids)}" for s, ids in ids_of.items()))

    if "inspect" in steps:
        print("[inspect] measuring the dataset properties the design relies on")
        write_json("data_facts.json", data_facts(ledger, profiles))

    if "pretrain" in steps:
        print("[pretrain] masked-event pretraining on training profiles, months up to", config.CUT_MONTH)
        tokenizer = EventTokenizer.fit(ledger["category"])
        store = EventStore(ledger, tokenizer)
        splits = split_by_source(profiles)
        mcfg = config.ModelConfig()
        tcfg = config.TrainConfig() if args.epochs is None else replace(config.TrainConfig(), epochs=args.epochs)
        model, report = pretrain(store, splits, mcfg, tcfg, device)
        report["train_profiles_by_source"] = {s: len(restrict(splits, ids)["train"]) for s, ids in ids_of.items()}
        torch.save({"model_state": {k: v.cpu() for k, v in model.state_dict().items()},
                    "model_config": asdict(mcfg), "train_config": asdict(tcfg),
                    "tokenizer": tokenizer.to_dict(), "splits": splits}, checkpoint)
        print(f"  wrote {checkpoint.relative_to(config.PROJECT_DIR)}")
        write_json("pretraining.json", report)

    if any(s in steps for s in ("evaluate", "compare", "export")):
        model, mcfg, tokenizer, splits, tcfg = load_encoder(checkpoint, device)
        store = EventStore(ledger, tokenizer)

    if "evaluate" in steps:
        for source, ids in ids_of.items():
            print(f"[evaluate] {source}: probe vs raw aggregates, embedding checks, cold start")
            part = restrict(splits, ids)
            evaluation = {"probe": probe_comparison(model, mcfg, store, part, device),
                          "diagnosis": where_the_signal_goes(model, mcfg, store, part, device),
                          "embedding_checks": embedding_checks(model, mcfg, store, part, profiles, device),
                          "cold_start": cold_start_check(store, part)}
            write_json(f"evaluation{suffix(source)}.json", evaluation)
            write_text(f"results{suffix(source)}.md", render_results(read_json("pretraining.json"), evaluation))

    if "compare" in steps:
        print(f"[compare] {COMBINED_NAME} vs {BASELINE_NAME} on the same starter-kit test profiles")
        base_model, base_mcfg, base_tokenizer, base_splits, base_tcfg = load_encoder(
            config.OUTPUT_DIR / "encoder.pt", device)
        part = restrict(splits, ids_of[config.PRIMARY_SOURCE])
        if part != base_splits:
            raise SystemExit("the starter-kit split differs from the one the baseline encoder used, "
                             "so the comparison would not be on the same people")
        encoders = {BASELINE_NAME: (base_model, base_mcfg, EventStore(ledger, base_tokenizer)),
                    COMBINED_NAME: (model, mcfg, store)}
        comparison = compare_encoders(encoders, part, profiles, base_tcfg, device)
        pretraining = read_json("pretraining.json")
        notes = [f"`{BASELINE_NAME}` is outputs/encoder.pt (trained on {len(base_splits['train'])} starter-kit "
                 f"profiles). `{COMBINED_NAME}` is outputs/combined/encoder.pt (trained on "
                 f"{pretraining['train_profiles']} profiles: "
                 + ", ".join(f"{n} {s}" for s, n in pretraining["train_profiles_by_source"].items())
                 + "). Same architecture, tokenizer and training settings; only the training people differ."]
        write_json("comparison_with_starter_only.json", comparison)
        write_text("comparison_with_starter_only.md",
                   render_comparison(comparison, "Does training on pragmatiq people help our users?", notes))

    if "export" in steps:
        source = sources.get(args.profile)
        if source is None:
            raise SystemExit(f"unknown profile {args.profile}")
        print(f"[export] profile fields for {args.profile} ({source})")
        if "display_name" not in profiles and config.DATA_DIR.exists():
            profiles = profiles.join(load_profiles(config.DATA_DIR)["display_name"])
        document = build_profile_document(args.profile, model, mcfg, store, restrict(splits, ids_of[source]),
                                          profiles, read_json(f"evaluation{suffix(source)}.json"), device)
        write_json(f"profile_fields_{args.profile}.json", document)
        for row in document["fields"]:
            print(f"    {row['label']:<34} {row['display']:<22} {row['provenance']:<14} "
                  f"confidence {row['confidence']:.2f}")

    print(f"done in {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
