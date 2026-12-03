"""Masked-event pretraining (plan step 2), early-stopped on held-out profiles.

The encoder only sees training profiles, and only months up to the cut (config.CUT_MONTH).
Validation profiles serve for early stopping; test profiles are never touched here.
"""
from __future__ import annotations

import math
import time

import numpy as np
import torch

from . import config
from .data import EventStore
from .model import IGNORE, PersonaEncoder, mask_events, pad_batch
from .tokenizer import MASK, EventTokenizer


def pick_device(name: str = "auto") -> torch.device:
    """CUDA if present, else CPU. Apple's MPS is deliberately not the default: for a
    model this small it measured about twice as slow as the M1 CPU per epoch."""
    if name != "auto":
        return torch.device(name)
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def build_model(tokenizer: EventTokenizer, mcfg: config.ModelConfig) -> PersonaEncoder:
    return PersonaEncoder(tokenizer.n_category, tokenizer.n_amount, tokenizer.n_recency, tokenizer.n_month,
                          n_relative=tokenizer.n_relative if mcfg.relative_amount else 0, d_model=mcfg.d_model, n_heads=mcfg.n_heads, n_layers=mcfg.n_layers,
                          d_ff=mcfg.d_ff, dropout=mcfg.dropout)


def sample_windows(pids, last_month: int, per_profile: int, rng: np.random.Generator,
                   tcfg: config.TrainConfig) -> list[tuple[str, int, int]]:
    """Random (profile, end month, length in months) windows ending on or before last_month."""
    longest = min(tcfg.max_window_months, last_month + 1)
    windows = []
    for pid in pids:
        for _ in range(per_profile):
            n = int(rng.integers(tcfg.min_window_months, longest + 1))
            windows.append((pid, int(rng.integers(n - 1, last_month + 1)), n))
    return windows


def length_batches(lengths, batch_size: int, rng: np.random.Generator) -> list[np.ndarray]:
    """Batch sequences of similar length together to cut padding, then shuffle the batches."""
    order = rng.permutation(len(lengths))
    order = order[np.argsort(np.asarray(lengths)[order], kind="stable")]
    batches = [order[i:i + batch_size] for i in range(0, len(order), batch_size)]
    rng.shuffle(batches)
    return batches


class FrequencyBaseline:
    """Population frequencies: P(category), and for each amount field P(field | category)
    when the category is visible, P(field) when it is hidden too.

    The reference the encoder has to beat: anything below this is what the population
    already tells you; anything above it was learned from the person's own history.
    """
    FIELDS = {"amount": (1, 1), "relative": (4, 2)}  # name -> (token column, target column)

    def __init__(self, seqs: list[np.ndarray], n_category: int, sizes: dict[str, int]):
        tokens = np.concatenate(seqs)
        self.tables = {}
        for name, size in sizes.items():
            joint = np.ones((n_category, size))  # add-one smoothing
            np.add.at(joint, (tokens[:, 0], tokens[:, self.FIELDS[name][0]]), 1.0)
            self.tables[name] = (joint / joint.sum(axis=1, keepdims=True), joint.sum(axis=0) / joint.sum())
            if name == "amount":
                self.p_category = joint.sum(axis=1) / joint.sum()

    def score(self, batches) -> dict:
        totals = {name: [0.0, 0.0, 0] for name in ("category", *self.tables)}
        for masked, _, targets in batches:
            m, t = masked.numpy(), targets.numpy()
            truth = t[..., 0][t[..., 0] != IGNORE]
            _add(totals["category"], -np.log(self.p_category[truth]).sum(),
                 (truth == self.p_category.argmax()).sum(), len(truth))
            for name, (given_category, marginal) in self.tables.items():
                column = self.FIELDS[name][1]
                keep = t[..., column] != IGNORE
                truth, seen = t[..., column][keep], m[..., 0][keep]
                probs = np.where((seen != MASK)[:, None], given_category[seen], marginal)
                _add(totals[name], -np.log(probs[np.arange(len(truth)), truth]).sum(),
                     (probs.argmax(axis=1) == truth).sum(), len(truth))
        return _summary(totals)


def _add(total: list, ce: float, hits: int, n: int) -> None:
    total[0] += float(ce)
    total[1] += float(hits)
    total[2] += int(n)


def _summary(totals: dict) -> dict:
    """Mean cross-entropy and accuracy per masked field; loss is the sum of the means."""
    out = {}
    for name, (ce, hits, n) in totals.items():
        out[f"{name}_ce"], out[f"{name}_acc"] = ce / n, hits / n
    out["loss"] = sum(out[f"{name}_ce"] for name in totals)
    return out


@torch.no_grad()
def score_masked(model: PersonaEncoder, batches, device) -> dict:
    model.eval()
    totals = {name: [0.0, 0.0, 0] for name in model.heads()}
    for masked, pad, targets in batches:
        states = model(masked.to(device), pad.to(device))
        targets = targets.to(device)
        for name, (head, column) in model.heads().items():
            keep = targets[..., column] != IGNORE
            logits, truth = head(states[keep]), targets[..., column][keep]
            _add(totals[name], torch.nn.functional.cross_entropy(logits, truth, reduction="sum").item(),
                 (logits.argmax(dim=1) == truth).sum().item(), len(truth))
    return _summary(totals)


def validation_batches(store: EventStore, pids, mcfg: config.ModelConfig, tcfg: config.TrainConfig,
                       seed: int = config.SEED) -> tuple[list[np.ndarray], list]:
    """Fixed validation windows and masks, so epochs (and encoders) are compared on
    identical questions. The same profiles and seed always give the same batches."""
    cut = store.month_index(config.CUT_MONTH)
    val_rng = np.random.default_rng(seed + 1)
    val_seqs = [store.tokens(*w) for w in sample_windows(pids, cut, 3, val_rng, tcfg)]
    mask_gen = torch.Generator().manual_seed(seed + 2)
    batches = []
    for idx in length_batches([len(s) for s in val_seqs], 128, val_rng):
        tokens, pad = pad_batch([val_seqs[i] for i in idx], mcfg.max_events)
        masked, targets = mask_events(tokens, pad, tcfg.mask_rate, tcfg.mask_category_prob, mask_gen)
        batches.append((masked, pad, targets))
    return val_seqs, batches


def pretrain(store: EventStore, splits: dict, mcfg: config.ModelConfig, tcfg: config.TrainConfig,
             device: torch.device, seed: int = config.SEED, log=print) -> tuple[PersonaEncoder, dict]:
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    tokenizer = store.tokenizer
    cut = store.month_index(config.CUT_MONTH)

    val_seqs, val_batches = validation_batches(store, splits["val"], mcfg, tcfg, seed)
    sizes = {"amount": tokenizer.n_amount}
    if mcfg.relative_amount:
        sizes["relative"] = tokenizer.n_relative
    reference = FrequencyBaseline([store.tokens(p, cut, cut + 1) for p in splits["train"]],
                                  tokenizer.n_category, sizes).score(val_batches)
    log("frequency baseline on validation: " + ", ".join(
        f"{name} CE {reference[f'{name}_ce']:.3f}" for name in ("category", *sizes)))

    model = build_model(tokenizer, mcfg).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=tcfg.lr, weight_decay=tcfg.weight_decay)
    schedule = torch.optim.lr_scheduler.LambdaLR(opt, lambda step: min(1.0, (step + 1) / tcfg.warmup_steps))
    train_gen = torch.Generator().manual_seed(seed + 3)
    history, best_loss, best_state, best_epoch, truncated = [], math.inf, None, 0, 0

    for epoch in range(1, tcfg.epochs + 1):
        started = time.time()
        model.train()
        seqs = [store.tokens(*w) for w in sample_windows(splits["train"], cut, tcfg.windows_per_profile, rng, tcfg)]
        truncated += sum(len(s) > mcfg.max_events for s in seqs)
        sums, steps = {}, 0
        for idx in length_batches([len(s) for s in seqs], tcfg.batch_size, rng):
            tokens, pad = pad_batch([seqs[i] for i in idx], mcfg.max_events)
            masked, targets = mask_events(tokens, pad, tcfg.mask_rate, tcfg.mask_category_prob, train_gen)
            losses = model.mlm_losses(masked.to(device), pad.to(device), targets.to(device))
            opt.zero_grad(set_to_none=True)
            sum(losses.values()).backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), tcfg.grad_clip)
            opt.step()
            schedule.step()
            for name, loss in losses.items():
                sums[name] = sums.get(name, 0.0) + loss.item()
            steps += 1
        val = score_masked(model, val_batches, device)
        history.append({"epoch": epoch, **{f"train_{k}_ce": v / steps for k, v in sums.items()},
                        **{f"val_{k}": v for k, v in val.items()}, "seconds": round(time.time() - started, 1)})
        accuracies = ", ".join(f"{name} acc {val[f'{name}_acc']:.3f}" for name in sums)
        log(f"epoch {epoch:2d}  train {sum(sums.values()) / steps:.3f}  val {val['loss']:.3f} "
            f"({accuracies})  {history[-1]['seconds']}s")
        if val["loss"] < best_loss - 1e-4:
            best_loss, best_epoch = val["loss"], epoch
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        elif epoch - best_epoch >= tcfg.patience:
            log(f"stopping: no validation improvement for {tcfg.patience} epochs")
            break

    model.load_state_dict(best_state)
    report = {
        "device": str(device),
        "train_profiles": len(splits["train"]),
        "validation_windows": len(val_seqs),
        "windows_truncated_to_max_events": int(truncated),
        "parameters": int(sum(p.numel() for p in model.parameters())),
        "best_epoch": best_epoch,
        "best_validation": {k.removeprefix("val_"): v for k, v in history[best_epoch - 1].items() if k.startswith("val_")},
        "frequency_baseline_validation": reference,
        "history": history,
    }
    return model, report
