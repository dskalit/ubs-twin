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
                          d_model=mcfg.d_model, n_heads=mcfg.n_heads, n_layers=mcfg.n_layers,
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
    """Population frequencies P(category), P(amount | category), P(amount).

    The reference the encoder has to beat: anything below this is what the population
    already tells you; anything above it was learned from the person's own history.
    """

    def __init__(self, seqs: list[np.ndarray], n_category: int, n_amount: int):
        category = np.concatenate([s[:, 0] for s in seqs])
        amount = np.concatenate([s[:, 1] for s in seqs])
        joint = np.ones((n_category, n_amount))  # add-one smoothing
        np.add.at(joint, (category, amount), 1.0)
        self.p_category = joint.sum(axis=1) / joint.sum()
        self.p_amount_given_category = joint / joint.sum(axis=1, keepdims=True)
        self.p_amount = joint.sum(axis=0) / joint.sum()

    def score(self, batches) -> dict:
        ce_c = ce_a = hit_c = hit_a = n_c = n_a = 0.0
        for masked, _, targets in batches:
            m, t = masked.numpy(), targets.numpy()
            c_true = t[..., 0][t[..., 0] != IGNORE]
            ce_c -= np.log(self.p_category[c_true]).sum()
            hit_c += (c_true == self.p_category.argmax()).sum()
            n_c += len(c_true)
            sel = t[..., 1] != IGNORE
            a_true, c_seen = t[..., 1][sel], m[..., 0][sel]
            probs = np.where((c_seen != MASK)[:, None], self.p_amount_given_category[c_seen], self.p_amount)
            ce_a -= np.log(probs[np.arange(len(a_true)), a_true]).sum()
            hit_a += (probs.argmax(axis=1) == a_true).sum()
            n_a += len(a_true)
        return _summary(ce_c, ce_a, hit_c, hit_a, n_c, n_a)


def _summary(ce_c, ce_a, hit_c, hit_a, n_c, n_a) -> dict:
    return {"category_ce": float(ce_c / n_c), "amount_ce": float(ce_a / n_a), "loss": float(ce_c / n_c + ce_a / n_a),
            "category_acc": float(hit_c / n_c), "amount_acc": float(hit_a / n_a)}


@torch.no_grad()
def score_masked(model: PersonaEncoder, batches, device) -> dict:
    model.eval()
    ce_c = ce_a = hit_c = hit_a = n_c = n_a = 0.0
    for masked, pad, targets in batches:
        states = model(masked.to(device), pad.to(device))
        targets = targets.to(device)
        for head, column in ((model.category_head, 0), (model.amount_head, 1)):
            keep = targets[..., column] != IGNORE
            logits, truth = head(states[keep]), targets[..., column][keep]
            ce = torch.nn.functional.cross_entropy(logits, truth, reduction="sum").item()
            hits = (logits.argmax(dim=1) == truth).sum().item()
            if column == 0:
                ce_c, hit_c, n_c = ce_c + ce, hit_c + hits, n_c + len(truth)
            else:
                ce_a, hit_a, n_a = ce_a + ce, hit_a + hits, n_a + len(truth)
    return _summary(ce_c, ce_a, hit_c, hit_a, n_c, n_a)


def pretrain(store: EventStore, splits: dict, mcfg: config.ModelConfig, tcfg: config.TrainConfig,
             device: torch.device, seed: int = config.SEED, log=print) -> tuple[PersonaEncoder, dict]:
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    tokenizer = store.tokenizer
    cut = store.month_index(config.CUT_MONTH)

    # Fixed validation windows and masks, so epochs are compared on identical questions.
    val_rng = np.random.default_rng(seed + 1)
    val_seqs = [store.tokens(*w) for w in sample_windows(splits["val"], cut, 3, val_rng, tcfg)]
    mask_gen = torch.Generator().manual_seed(seed + 2)
    val_batches = []
    for idx in length_batches([len(s) for s in val_seqs], 128, val_rng):
        tokens, pad = pad_batch([val_seqs[i] for i in idx], mcfg.max_events)
        masked, targets = mask_events(tokens, pad, tcfg.mask_rate, tcfg.mask_category_prob, mask_gen)
        val_batches.append((masked, pad, targets))
    reference = FrequencyBaseline([store.tokens(p, cut, cut + 1) for p in splits["train"]],
                                  tokenizer.n_category, tokenizer.n_amount).score(val_batches)
    log(f"frequency baseline on validation: category CE {reference['category_ce']:.3f}, "
        f"amount CE {reference['amount_ce']:.3f}")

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
        sums, steps = np.zeros(2), 0
        for idx in length_batches([len(s) for s in seqs], tcfg.batch_size, rng):
            tokens, pad = pad_batch([seqs[i] for i in idx], mcfg.max_events)
            masked, targets = mask_events(tokens, pad, tcfg.mask_rate, tcfg.mask_category_prob, train_gen)
            loss_c, loss_a = model.mlm_losses(masked.to(device), pad.to(device), targets.to(device))
            opt.zero_grad(set_to_none=True)
            (loss_c + loss_a).backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), tcfg.grad_clip)
            opt.step()
            schedule.step()
            sums += (loss_c.item(), loss_a.item())
            steps += 1
        val = score_masked(model, val_batches, device)
        history.append({"epoch": epoch, "train_category_ce": sums[0] / steps, "train_amount_ce": sums[1] / steps,
                        **{f"val_{k}": v for k, v in val.items()}, "seconds": round(time.time() - started, 1)})
        log(f"epoch {epoch:2d}  train {sums.sum() / steps:.3f}  val {val['loss']:.3f} "
            f"(category acc {val['category_acc']:.3f}, amount acc {val['amount_acc']:.3f})  "
            f"{history[-1]['seconds']}s")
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
