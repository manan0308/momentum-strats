"""Allocator architectures, in increasing order of capacity.

All three share the same contract: a ``(batch, seq, n_sleeves, n_features)``
tensor in, a ``(batch, seq, n_sleeves)`` tensor of long-only weights out. The
encoder is applied to each sleeve independently with *shared* weights -- the
paper's structure, where one network scores every asset -- and the
cross-sectional decision is made by the softmax that follows.

The deck's DMN emits ``tanh`` positions in (-1, 1) because it trades assets long
and short. We are allocating capital *between our own strategies*, so shorting a
sleeve is not a thing we can do; the head is a capped softmax over sleeves
instead, which keeps weights long-only and summing to one.

``MomentumTransformerAllocator`` adapts ``CausalSelfAttention`` /
``GatedLinearUnit`` / ``CausalAttnBlock`` / ``MomentumTransformer`` from
``REPO/strategies/columbia/code/tft.py`` (itself a miniature of Wood/Zohren,
arXiv 2112.08534). The code is copied and modified rather than imported, so the
two trees stay independent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import torch
import torch.nn.functional as F
from torch import nn

NEG_INF = -1e9


# ---------------------------------------------------------------------------
# Head: long-only weights with a per-sleeve cap
# ---------------------------------------------------------------------------
def capped_softmax(
    scores: torch.Tensor,
    available: torch.Tensor,
    cap: float,
    n_iter: int = 4,
) -> torch.Tensor:
    """Softmax over available sleeves, then redistribute anything above ``cap``.

    Water-filling: clip the over-cap mass, hand it back to the sleeves that
    still have room, in proportion to that room. With nine sleeves and a 50%
    cap at most two can bind, so a few passes converge. Every operation is
    differentiable almost everywhere, so the Sharpe gradient flows through.
    """
    masked = scores.masked_fill(~available, NEG_INF)
    w = torch.softmax(masked, dim=-1)
    w = w * available

    n_avail = available.sum(dim=-1, keepdim=True).clamp(min=1)
    # If the cap is tighter than equal weight, equal weight is the only answer.
    floor = 1.0 / n_avail.to(w.dtype)
    if cap <= 0:
        raise ValueError("cap must be positive")

    for _ in range(n_iter):
        excess = (w - cap).clamp(min=0.0).sum(dim=-1, keepdim=True)
        w = w.clamp(max=cap)
        room = (cap - w) * available
        total_room = room.sum(dim=-1, keepdim=True)
        w = w + excess * room / total_room.clamp(min=1e-9)

    w = torch.where(floor > cap, floor * available, w)
    return w / w.sum(dim=-1, keepdim=True).clamp(min=1e-9)


# ---------------------------------------------------------------------------
# Encoders (shared across sleeves)
# ---------------------------------------------------------------------------
class LinearEncoder(nn.Module):
    """Reference model: a single affine map of the feature vector to a score."""

    def __init__(self, n_features: int, **_: object) -> None:
        super().__init__()
        self.head = nn.Linear(n_features, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # (B, S, F) -> (B, S)
        return self.head(x).squeeze(-1)


class LSTMEncoder(nn.Module):
    """Deck §2 (p.8): the LSTM Deep Momentum Network, minus the tanh head."""

    def __init__(
        self, n_features: int, d_model: int = 16, dropout: float = 0.3, **_: object
    ) -> None:
        super().__init__()
        self.lstm = nn.LSTM(n_features, d_model, num_layers=1, batch_first=True)
        self.dropout = nn.Dropout(dropout)
        self.head = nn.Linear(d_model, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h, _ = self.lstm(x)
        return self.head(self.dropout(h)).squeeze(-1)


def causal_mask(seq_len: int, device: torch.device) -> torch.Tensor:
    """Lower-triangular boolean mask; True where attention is allowed."""
    return torch.tril(torch.ones(seq_len, seq_len, dtype=torch.bool, device=device))


class GatedLinearUnit(nn.Module):
    """TFT-style GLU gate (adapted from columbia/code/tft.py)."""

    def __init__(self, d_model: int, dropout: float) -> None:
        super().__init__()
        self.dropout = nn.Dropout(dropout)
        self.fc = nn.Linear(d_model, d_model)
        self.gate = nn.Linear(d_model, d_model)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.dropout(x)
        return self.fc(x) * torch.sigmoid(self.gate(x))


class CausalSelfAttention(nn.Module):
    """Multi-head self-attention under a causal mask (columbia/code/tft.py).

    Modified to optionally return the averaged attention weights, which is what
    the deck's §4 interpretability plots (pp.29-30) are built from.
    """

    def __init__(self, d_model: int, n_heads: int, dropout: float) -> None:
        super().__init__()
        if d_model % n_heads != 0:
            raise ValueError("d_model must be divisible by n_heads")
        self.n_heads = n_heads
        self.d_head = d_model // n_heads
        self.qkv = nn.Linear(d_model, 3 * d_model)
        self.proj = nn.Linear(d_model, d_model)
        self.dropout = dropout

    def forward(
        self, h: torch.Tensor, allow_mask: torch.Tensor, need_weights: bool = False
    ) -> tuple[torch.Tensor, torch.Tensor | None]:
        b, s, d = h.shape
        qkv = self.qkv(h).reshape(b, s, 3, self.n_heads, self.d_head)
        q, k, v = qkv.unbind(dim=2)
        q, k, v = q.transpose(1, 2), k.transpose(1, 2), v.transpose(1, 2)

        if need_weights:
            attn = (q @ k.transpose(-2, -1)) / math.sqrt(self.d_head)
            attn = attn.masked_fill(~allow_mask, float("-inf")).softmax(dim=-1)
            out = attn @ v
            weights = attn.mean(dim=1).detach()
        else:
            out = F.scaled_dot_product_attention(
                q, k, v,
                attn_mask=allow_mask,
                dropout_p=self.dropout if self.training else 0.0,
            )
            weights = None
        out = out.transpose(1, 2).reshape(b, s, d)
        return self.proj(out), weights


class CausalAttnBlock(nn.Module):
    """Causal MHA + GLU gate, each with a residual and LayerNorm."""

    def __init__(self, d_model: int, n_heads: int, dropout: float) -> None:
        super().__init__()
        self.attn = CausalSelfAttention(d_model, n_heads, dropout)
        self.norm1 = nn.LayerNorm(d_model)
        self.gate = GatedLinearUnit(d_model, dropout)
        self.norm2 = nn.LayerNorm(d_model)

    def forward(
        self, h: torch.Tensor, allow_mask: torch.Tensor, need_weights: bool = False
    ) -> tuple[torch.Tensor, torch.Tensor | None]:
        attn_out, weights = self.attn(h, allow_mask, need_weights)
        h = self.norm1(h + attn_out)
        h = self.norm2(h + self.gate(h))
        return h, weights


class MomentumTransformerEncoder(nn.Module):
    """Deck §4 (p.26): decoder-only TFT -- LSTM for local, attention for long range."""

    def __init__(
        self,
        n_features: int,
        d_model: int = 16,
        n_heads: int = 2,
        n_blocks: int = 1,
        dropout: float = 0.3,
        use_lstm: bool = True,
        **_: object,
    ) -> None:
        super().__init__()
        self.use_lstm = use_lstm
        self.input_proj = nn.Linear(n_features, d_model)
        if use_lstm:
            self.lstm = nn.LSTM(d_model, d_model, num_layers=1, batch_first=True)
        self.blocks = nn.ModuleList(
            [CausalAttnBlock(d_model, n_heads, dropout) for _ in range(n_blocks)]
        )
        self.dropout = nn.Dropout(dropout)
        self.head = nn.Linear(d_model, 1)
        self.last_attention: torch.Tensor | None = None

    def forward(self, x: torch.Tensor, need_weights: bool = False) -> torch.Tensor:
        h = self.input_proj(x)
        if self.use_lstm:
            h, _ = self.lstm(h)
        allow = causal_mask(h.shape[1], h.device)
        collected = []
        for block in self.blocks:
            h, w = block(h, allow, need_weights)
            if w is not None:
                collected.append(w)
        self.last_attention = collected[-1] if collected else None
        return self.head(self.dropout(h)).squeeze(-1)


# ---------------------------------------------------------------------------
# Allocator wrapper
# ---------------------------------------------------------------------------
ENCODERS = {
    "linear": LinearEncoder,
    "lstm": LSTMEncoder,
    "transformer": MomentumTransformerEncoder,
}


@dataclass
class AllocatorConfig:
    arch: str = "transformer"
    n_features: int = 12
    d_model: int = 16
    n_heads: int = 2
    n_blocks: int = 1
    dropout: float = 0.3
    cap: float = 0.5


class Allocator(nn.Module):
    """Shared per-sleeve encoder + capped softmax across sleeves."""

    def __init__(self, cfg: AllocatorConfig) -> None:
        super().__init__()
        if cfg.arch not in ENCODERS:
            raise KeyError(f"unknown arch {cfg.arch!r}; have {sorted(ENCODERS)}")
        self.cfg = cfg
        self.encoder = ENCODERS[cfg.arch](
            n_features=cfg.n_features,
            d_model=cfg.d_model,
            n_heads=cfg.n_heads,
            n_blocks=cfg.n_blocks,
            dropout=cfg.dropout,
        )

    def scores(self, x: torch.Tensor, need_weights: bool = False) -> torch.Tensor:
        """x: (B, S, N, F) -> (B, S, N)."""
        b, s, n, f = x.shape
        flat = x.permute(0, 2, 1, 3).reshape(b * n, s, f)
        if need_weights and isinstance(self.encoder, MomentumTransformerEncoder):
            out = self.encoder(flat, need_weights=True)
        else:
            out = self.encoder(flat)
        return out.reshape(b, n, s).permute(0, 2, 1)

    def forward(
        self, x: torch.Tensor, available: torch.Tensor, need_weights: bool = False
    ) -> torch.Tensor:
        """x: (B, S, N, F), available: (B, S, N) bool -> weights (B, S, N)."""
        return capped_softmax(
            self.scores(x, need_weights=need_weights), available, self.cfg.cap
        )

    def n_params(self) -> int:
        return sum(p.numel() for p in self.parameters())


if __name__ == "__main__":
    torch.manual_seed(0)
    b, s, n, f = 4, 126, 9, 12
    x = torch.randn(b, s, n, f)
    avail = torch.ones(b, s, n, dtype=torch.bool)
    avail[:, :, 7] = False  # gilt not yet listed

    for arch in ENCODERS:
        model = Allocator(AllocatorConfig(arch=arch, n_features=f))
        w = model(x, avail)
        assert w.shape == (b, s, n)
        assert torch.allclose(w.sum(-1), torch.ones(b, s), atol=1e-5), arch
        assert w.max() <= 0.5 + 1e-5, f"{arch} breached the cap: {w.max()}"
        assert float(w[:, :, 7].abs().max()) == 0.0, f"{arch} held an unavailable sleeve"
        print(f"{arch:<12} params={model.n_params():>6}  max_w={w.max():.4f}  min_w={w.min():.5f}")

    # Cap must bind when the scores are extreme.
    model = Allocator(AllocatorConfig(arch="linear", n_features=f))
    hard = torch.zeros(1, 1, n)
    hard[0, 0, 0] = 50.0
    w = capped_softmax(hard, torch.ones(1, 1, n, dtype=torch.bool), 0.5)
    print(f"extreme score -> max weight {w.max():.4f} (cap 0.5), sums to {w.sum():.4f}")
    assert abs(float(w.max()) - 0.5) < 1e-4
    print("models OK")
