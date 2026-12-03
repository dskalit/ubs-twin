"""Tiny transformer over a person's event tokens (plan section 3.2, step 2).

Masked-event pretraining: hide some events and predict them from the rest. Every
masked event hides its amount and half of them also hide their category, so the model
has to learn both what a month usually contains and how large this particular
person's salary, rent or grocery runs are. That personal part is what the embedding is
meant to carry.

There is no positional encoding. An event's place in time comes only from its recency
and calendar-month tokens, as the plan intends.
"""
from __future__ import annotations

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from .tokenizer import MASK, PAD

IGNORE = -100


class PersonaEncoder(nn.Module):
    def __init__(self, n_category: int, n_amount: int, n_recency: int, n_month: int, d_model: int = 64,
                 n_heads: int = 4, n_layers: int = 2, d_ff: int = 256, dropout: float = 0.1):
        super().__init__()
        self.category = nn.Embedding(n_category, d_model, padding_idx=PAD)
        self.amount = nn.Embedding(n_amount, d_model, padding_idx=PAD)
        self.recency = nn.Embedding(n_recency, d_model, padding_idx=PAD)
        self.month = nn.Embedding(n_month, d_model, padding_idx=PAD)
        layer = nn.TransformerEncoderLayer(d_model, n_heads, d_ff, dropout, batch_first=True, norm_first=True)
        self.encoder = nn.TransformerEncoder(layer, n_layers, enable_nested_tensor=False)
        self.norm = nn.LayerNorm(d_model)
        self.category_head = nn.Linear(d_model, n_category)
        self.amount_head = nn.Linear(d_model, n_amount)

    def forward(self, tokens: torch.Tensor, pad_mask: torch.Tensor) -> torch.Tensor:
        """tokens (B, L, 4) ids, pad_mask (B, L) True on padding -> (B, L, d_model) event states."""
        x = (self.category(tokens[..., 0]) + self.amount(tokens[..., 1])
             + self.recency(tokens[..., 2]) + self.month(tokens[..., 3]))
        return self.norm(self.encoder(x, src_key_padding_mask=pad_mask))

    def mlm_losses(self, tokens, pad_mask, targets) -> tuple[torch.Tensor, torch.Tensor]:
        """Cross-entropy on the hidden categories and on the hidden amounts."""
        states = self(tokens, pad_mask)
        return (_masked_cross_entropy(self.category_head(states), targets[..., 0]),
                _masked_cross_entropy(self.amount_head(states), targets[..., 1]))

    @torch.no_grad()
    def embed(self, tokens, pad_mask) -> torch.Tensor:
        """One vector per person: the mean of their event states."""
        states = self(tokens, pad_mask)
        keep = (~pad_mask).unsqueeze(-1).to(states.dtype)
        return (states * keep).sum(1) / keep.sum(1).clamp(min=1.0)


def _masked_cross_entropy(logits: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
    keep = target != IGNORE
    if not bool(keep.any()):
        return logits.sum() * 0.0
    return F.cross_entropy(logits[keep], target[keep])


def pad_batch(seqs: list[np.ndarray], max_events: int) -> tuple[torch.Tensor, torch.Tensor]:
    """Right-pad token arrays into (B, L, 4); a window longer than max_events keeps its latest events."""
    seqs = [s[-max_events:] for s in seqs]
    if any(len(s) == 0 for s in seqs):
        raise ValueError("empty event window")  # an all-padding row would make attention return NaN
    length = max(len(s) for s in seqs)
    tokens = np.zeros((len(seqs), length, 4), dtype=np.int64)
    pad = np.ones((len(seqs), length), dtype=bool)
    for i, s in enumerate(seqs):
        tokens[i, :len(s)] = s
        pad[i, :len(s)] = False
    return torch.from_numpy(tokens), torch.from_numpy(pad)


def mask_events(tokens: torch.Tensor, pad_mask: torch.Tensor, rate: float, category_prob: float,
                generator: torch.Generator) -> tuple[torch.Tensor, torch.Tensor]:
    """Pick about `rate` of each sequence's events (at least one), hide their amount and,
    with probability `category_prob`, their category. Returns masked tokens and targets
    (B, L, 2) holding the hidden [category, amount] ids, IGNORE elsewhere."""
    shape = pad_mask.shape
    pick = (torch.rand(shape, generator=generator) < rate) & ~pad_mask
    empty = ~pick.any(dim=1)
    if bool(empty.any()):
        score = torch.rand(shape, generator=generator).masked_fill(pad_mask, -1.0)
        rows = empty.nonzero(as_tuple=True)[0]
        pick[rows, score[rows].argmax(dim=1)] = True
    hide_category = pick & (torch.rand(shape, generator=generator) < category_prob)

    targets = torch.full((*shape, 2), IGNORE, dtype=torch.long)
    targets[..., 0] = torch.where(hide_category, tokens[..., 0], IGNORE)
    targets[..., 1] = torch.where(pick, tokens[..., 1], IGNORE)
    masked = tokens.clone()
    masked[..., 0] = torch.where(hide_category, MASK, tokens[..., 0])
    masked[..., 1] = torch.where(pick, MASK, tokens[..., 1])
    return masked, targets
