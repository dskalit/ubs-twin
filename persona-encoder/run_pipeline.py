#!/usr/bin/env python3
"""Run the persona encoder end to end, or one step at a time.

    python run_pipeline.py                        # inspect, pretrain, evaluate, export
    python run_pipeline.py pretrain --epochs 3    # a single step
    python run_pipeline.py export --profile P00004

Everything it writes lands in outputs/.
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, replace

import torch

from persona_encoder import config
from persona_encoder.data import EventStore, load_ledger, load_profiles, split_profiles
from persona_encoder.evaluate import (cold_start_check, embedding_checks, probe_comparison, render_results,
                                       where_the_signal_goes)
from persona_encoder.export import build_profile_document
from persona_encoder.facts import data_facts
from persona_encoder.tokenizer import EventTokenizer
from persona_encoder.train import build_model, pick_device, pretrain

OUT = config.OUTPUT_DIR
CHECKPOINT = OUT / "encoder.pt"
STEPS = ("inspect", "pretrain", "evaluate", "export")


def write_json(name: str, payload) -> None:
    path = OUT / name
    path.write_text(json.dumps(payload, indent=2, default=float) + "\n")
    print(f"  wrote {path.relative_to(config.PROJECT_DIR)}")


def read_json(name: str):
    path = OUT / name
    if not path.exists():
        raise SystemExit(f"{path.relative_to(config.PROJECT_DIR)} is missing: run the step that writes it first")
    return json.loads(path.read_text())


def load_encoder(device):
    if not CHECKPOINT.exists():
        raise SystemExit("no trained encoder yet: run `python run_pipeline.py pretrain` first")
    state = torch.load(CHECKPOINT, map_location="cpu", weights_only=True)
    tokenizer = EventTokenizer.from_dict(state["tokenizer"])
    mcfg = config.ModelConfig(**state["model_config"])
    model = build_model(tokenizer, mcfg)
    model.load_state_dict(state["model_state"])
    return model.to(device).eval(), mcfg, tokenizer, state["splits"]


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", nargs="?", default="all", choices=("all", *STEPS))
    parser.add_argument("--device", default="auto", help="auto, cpu, mps or cuda (default: auto)")
    parser.add_argument("--epochs", type=int, help="override the maximum number of pretraining epochs")
    parser.add_argument("--profile", default=config.DEMO_PROFILE_ID, help="profile to export (default: Alexia)")
    args = parser.parse_args(argv)

    started = time.time()
    OUT.mkdir(exist_ok=True)
    device = pick_device(args.device)
    steps = STEPS if args.step == "all" else (args.step,)
    print(f"device {device}; loading the synthetic ledger from {config.DATA_DIR}")
    ledger, profiles = load_ledger(), load_profiles()

    if "inspect" in steps:
        print("[inspect] measuring the dataset properties the design relies on")
        write_json("data_facts.json", data_facts(ledger, profiles))

    if "pretrain" in steps:
        print("[pretrain] masked-event pretraining on training profiles, months up to", config.CUT_MONTH)
        tokenizer = EventTokenizer.fit(ledger["category"])
        store = EventStore(ledger, tokenizer)
        splits = split_profiles(profiles)
        mcfg = config.ModelConfig()
        tcfg = config.TrainConfig() if args.epochs is None else replace(config.TrainConfig(), epochs=args.epochs)
        model, report = pretrain(store, splits, mcfg, tcfg, device)
        torch.save({"model_state": {k: v.cpu() for k, v in model.state_dict().items()},
                    "model_config": asdict(mcfg), "train_config": asdict(tcfg),
                    "tokenizer": tokenizer.to_dict(), "splits": splits}, CHECKPOINT)
        print(f"  wrote {CHECKPOINT.relative_to(config.PROJECT_DIR)}")
        write_json("pretraining.json", report)

    if "evaluate" in steps or "export" in steps:
        model, mcfg, tokenizer, splits = load_encoder(device)
        store = EventStore(ledger, tokenizer)

    if "evaluate" in steps:
        print("[evaluate] probe vs raw aggregates, embedding checks, cold start")
        evaluation = {"probe": probe_comparison(model, mcfg, store, splits, device),
                      "diagnosis": where_the_signal_goes(model, mcfg, store, splits, device),
                      "embedding_checks": embedding_checks(model, mcfg, store, splits, profiles, device),
                      "cold_start": cold_start_check(store, splits)}
        write_json("evaluation.json", evaluation)
        (OUT / "results.md").write_text(render_results(read_json("pretraining.json"), evaluation))
        print(f"  wrote {(OUT / 'results.md').relative_to(config.PROJECT_DIR)}")

    if "export" in steps:
        print(f"[export] profile fields for {args.profile}")
        document = build_profile_document(args.profile, model, mcfg, store, splits, profiles,
                                          read_json("evaluation.json"), device)
        write_json(f"profile_fields_{args.profile}.json", document)
        for row in document["fields"]:
            print(f"    {row['label']:<34} {row['display']:<22} {row['provenance']:<14} "
                  f"confidence {row['confidence']:.2f}")

    print(f"done in {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
