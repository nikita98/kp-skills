"""Two networks of clean_voice.py, inference only, CPU. Needs torch and numpy.

MossFormer2_SE_48K   removes noise and room tails with a mask: the voice itself is kept, not re-synthesised.
                     Reduced from ClearerVoice-Studio (Alibaba), Apache-2.0.
LavaSR v2            draws the top the phone did not record. Reduced from LavaSR, Apache-2.0, and Vocos, MIT.
Notices: THIRD-PARTY.md. Module and parameter names repeat the checkpoints, so the published weights load as they are.
"""
from __future__ import annotations

import math

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

SR = 48000


# ---------------------------------------------------------------------------------------------------- MossFormer2
class ScaleNorm(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.scale = dim ** -0.5
        self.g = nn.Parameter(torch.ones(1))

    def forward(self, x):
        return x / (torch.norm(x, dim=-1, keepdim=True) * self.scale).clamp(min=1e-5) * self.g


class Swap(nn.Module):
    def forward(self, x):
        return x.transpose(1, 2)


class Depthwise(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.conv = nn.Conv1d(dim, dim, 17, padding=8, groups=dim, bias=False)

    def forward(self, x):
        return self.conv(x)


class ConvModule(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.sequential = nn.Sequential(Swap(), Depthwise(dim))

    def forward(self, x):
        return x + self.sequential(x).transpose(1, 2)


class FFConvM(nn.Module):
    def __init__(self, dim_in, dim_out, norm):
        super().__init__()
        self.mdl = nn.Sequential(norm(dim_in), nn.Linear(dim_in, dim_out), nn.SiLU(), ConvModule(dim_out))

    def forward(self, x):
        return self.mdl(x)


class OffsetScale(nn.Module):
    def __init__(self, dim, heads):
        super().__init__()
        self.gamma = nn.Parameter(torch.ones(heads, dim))
        self.beta = nn.Parameter(torch.zeros(heads, dim))

    def forward(self, x):
        return (x.unsqueeze(-2) * self.gamma + self.beta).unbind(dim=-2)


class Rotary(nn.Module):
    """Rotary position embedding of the first 32 channels (as rotary-embedding-torch does it)."""

    def __init__(self, dim=32):
        super().__init__()
        self.freqs = nn.Parameter(1. / (10000 ** (torch.arange(0, dim, 2).float() / dim)))

    def forward(self, x):
        a = torch.outer(torch.arange(x.shape[-2], dtype=self.freqs.dtype), self.freqs).repeat_interleave(2, dim=-1)
        d = a.shape[-1]
        y, rest = x[..., :d], x[..., d:]
        half = torch.stack((-y[..., 1::2], y[..., ::2]), dim=-1).flatten(-2)
        return torch.cat((y * a.cos() + half * a.sin(), rest), dim=-1)


class Flash(nn.Module):
    def __init__(self, dim, rotary, group=256, qk=128):
        super().__init__()
        self.group = group
        self.rotary_pos_emb = rotary
        self.to_hidden = FFConvM(dim, dim * 4, ScaleNorm)
        self.to_qk = FFConvM(dim, qk, ScaleNorm)
        self.qk_offset_scale = OffsetScale(qk, heads=4)
        self.to_out = FFConvM(dim * 2, dim, ScaleNorm)

    def forward(self, x):
        shift, keep = x.chunk(2, dim=-1)
        y = torch.cat((F.pad(shift, (0, 0, 1, -1)), keep), dim=-1)
        v, u = self.to_hidden(y).chunk(2, dim=-1)
        quad_q, lin_q, quad_k, lin_k = (self.rotary_pos_emb(t) for t in self.qk_offset_scale(self.to_qk(y)))
        n, g = x.shape[1], self.group
        pad = -n % g
        quad_q, quad_k, lin_q, lin_k, v2, u2 = (
            F.pad(t, (0, 0, 0, pad)).unflatten(1, (-1, g)) for t in (quad_q, quad_k, lin_q, lin_k, v, u))
        attn = F.relu(quad_q @ quad_k.transpose(-1, -2) / g) ** 2
        if pad:
            attn[:, -1, :, g - pad:] = 0.
        res = []
        for t in (v2, u2):
            ctx = lin_k.flatten(1, 2).transpose(1, 2) @ t.flatten(1, 2) / n
            res.append((attn @ t + lin_q @ ctx.unsqueeze(1)).flatten(1, 2)[:, :n])
        return x + self.to_out(res[1] * v * torch.sigmoid(res[0] * u))


class ChannelNorm(nn.LayerNorm):
    def forward(self, x):
        return super().forward(x.transpose(1, 2)).transpose(1, 2)


class Fsmn(nn.Module):
    def __init__(self, dim, order=20):
        super().__init__()
        self.order = order
        self.linear = nn.Linear(dim, dim)
        self.project = nn.Linear(dim, dim, bias=False)
        self.conv1 = nn.Conv2d(dim, dim, (2 * order - 1, 1), groups=dim, bias=False)

    def forward(self, x):
        p = self.project(F.relu(self.linear(x))).transpose(1, 2).unsqueeze(-1)
        y = p + self.conv1(F.pad(p, (0, 0, self.order - 1, self.order - 1)))
        return x + y.squeeze(-1).transpose(1, 2)


class GatedFsmn(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.to_u = FFConvM(dim, dim, nn.LayerNorm)
        self.to_v = FFConvM(dim, dim, nn.LayerNorm)
        self.fsmn = Fsmn(dim)

    def forward(self, x):
        return self.to_v(x) * self.fsmn(self.to_u(x)) + x


class GatedBlock(nn.Module):
    def __init__(self, dim, inner=256):
        super().__init__()
        self.conv1 = nn.Sequential(nn.Conv1d(dim, inner, 1), nn.PReLU())
        self.norm1 = ChannelNorm(inner)
        self.gated_fsmn = GatedFsmn(inner)
        self.norm2 = ChannelNorm(inner)
        self.conv2 = nn.Conv1d(inner, dim, 1)

    def forward(self, x):
        y = self.norm1(self.conv1(x.transpose(1, 2))).transpose(1, 2)
        return self.conv2(self.norm2(self.gated_fsmn(y).transpose(1, 2))).transpose(1, 2) + x


class Blocks(nn.Module):
    def __init__(self, dim, depth):
        super().__init__()
        rotary = Rotary()
        self.fsmn = nn.ModuleList(GatedBlock(dim) for _ in range(depth))
        self.layers = nn.ModuleList(Flash(dim, rotary) for _ in range(depth))

    def forward(self, x):
        for flash, fsmn in zip(self.layers, self.fsmn):
            x = fsmn(flash(x))
        return x


class Intra(nn.Module):
    def __init__(self, dim, depth):
        super().__init__()
        self.mossformerM = Blocks(dim, depth)
        self.norm = nn.LayerNorm(dim, eps=1e-6)

    def forward(self, x):
        return self.norm(self.mossformerM(x))


class Computation(nn.Module):
    def __init__(self, dim, depth):
        super().__init__()
        self.intra_mdl = Intra(dim, depth)
        self.intra_norm = nn.GroupNorm(1, dim, eps=1e-8)

    def forward(self, x):
        return self.intra_norm(self.intra_mdl(x.transpose(1, 2)).transpose(1, 2)) + x


class SinuEmbedding(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.scale = nn.Parameter(torch.ones(1))
        self.register_buffer("inv_freq", 1. / (10000 ** (torch.arange(0, dim, 2).float() / dim)))

    def forward(self, n):
        a = torch.outer(torch.arange(n).type_as(self.inv_freq), self.inv_freq)
        return torch.cat((a.sin(), a.cos()), dim=-1) * self.scale


class MaskNet(nn.Module):
    def __init__(self, n_in=180, dim=512, n_out=961, depth=24):
        super().__init__()
        self.norm = nn.GroupNorm(1, n_in, eps=1e-8)
        self.conv1d_encoder = nn.Conv1d(n_in, dim, 1, bias=False)
        self.pos_enc = SinuEmbedding(dim)
        self.mdl = Computation(dim, depth)
        self.conv1d_out = nn.Conv1d(dim, dim * 2, 1)
        self.conv1_decoder = nn.Conv1d(dim, n_out, 1, bias=False)
        self.prelu = nn.PReLU()
        self.output = nn.Sequential(nn.Conv1d(dim, dim, 1), nn.Tanh())
        self.output_gate = nn.Sequential(nn.Conv1d(dim, dim, 1), nn.Sigmoid())

    def forward(self, x):  # (1, 180, T) -> (961, T), the mask of the first (speech) output
        x = self.conv1d_encoder(self.norm(x))
        x = x + self.pos_enc(x.shape[-1]).T
        x = self.conv1d_out(self.prelu(self.mdl(x)))
        x = x[:, :x.shape[1] // 2]
        return F.relu(self.conv1_decoder(self.output(x) * self.output_gate(x)))[0]


class Moss(nn.Module):
    WIN, HOP, MEL = 1920, 384, 60

    def __init__(self, weights):
        super().__init__()
        self.mossformer = MaskNet()
        st = torch.load(weights, map_location="cpu", weights_only=True)
        st = st.get("model", st)
        st = {k.split("mossformer.", 1)[1]: v for k, v in st.items() if "mossformer." in k}
        own = self.mossformer.state_dict()
        missing = [k for k in own if k not in st]
        if missing:
            raise ValueError(f"веса MossFormer2 не подходят: нет {missing[:3]}")
        self.mossformer.load_state_dict({k: st[k] for k in own})
        self.eval()
        n = torch.arange(self.WIN)
        self.window = 0.54 - 0.46 * torch.cos(2 * math.pi * n / (self.WIN - 1))
        self.mel = self._mel()

    def _mel(self):
        """Kaldi mel filters: 20 Hz .. 24 kHz, FFT 2048."""
        def m(f):
            return 1127. * np.log(1 + f / 700.)
        lo, hi = m(20.), m(SR / 2)
        step = (hi - lo) / (self.MEL + 1)
        f = m(np.arange(1024) * SR / 2048)
        left = (lo + np.arange(self.MEL) * step)[:, None]
        w = np.maximum(0, np.minimum((f - left) / step, (left + 2 * step - f) / step))
        return torch.from_numpy(np.pad(w, ((0, 0), (0, 1)))).float()

    def features(self, x):
        """Kaldi filter banks with first and second deltas. Dither has a fixed seed: the same input, the same output."""
        fr = x.unfold(0, self.WIN, self.HOP)
        fr = fr + torch.randn(fr.shape, generator=torch.Generator().manual_seed(0))
        fr = fr - fr.mean(1, keepdim=True)
        fr = fr - 0.97 * torch.cat((fr[:, :1], fr[:, :-1]), dim=1)
        p = torch.fft.rfft(fr * self.window, n=2048).abs() ** 2
        b = torch.log((p @ self.mel.T).clamp(min=torch.finfo(torch.float32).eps)).T  # (60, T)

        def delta(t):
            k = torch.arange(-2., 3.).view(1, 1, -1) / 10
            return F.conv1d(F.pad(t[:, None], (2, 2), mode="replicate"), k)[:, 0]
        d = delta(b)
        return torch.cat((b, d, delta(d)))[None]

    def segment(self, x):
        mask = self.mossformer(self.features(x))
        spec = torch.stft(x, self.WIN, self.HOP, self.WIN, window=self.window, center=False, return_complex=True)
        fr = torch.fft.irfft(spec * mask, n=self.WIN, dim=0) * self.window[:, None]
        size = (1, (fr.shape[1] - 1) * self.HOP + self.WIN)
        y = F.fold(fr[None], size, (1, self.WIN), stride=(1, self.HOP))[0, 0, 0]
        w = F.fold((self.window ** 2)[None, :, None].expand(1, -1, fr.shape[1]), size, (1, self.WIN),
                   stride=(1, self.HOP))[0, 0, 0]
        return F.pad(y / w.clamp(min=1e-8), (0, len(x) - size[1]))

    @torch.inference_mode()
    def forward(self, x: np.ndarray, progress=None) -> np.ndarray:
        """Windows of 4 s every 3 s; half a second at each edge of a window is dropped."""
        win, hop, edge = 4 * SR, 3 * SR, SR // 2
        n = max(1, math.ceil((len(x) - hop) / hop)) if len(x) > win - 2 * edge else 1
        n = max(n, math.ceil(len(x) / hop))
        y = torch.from_numpy(np.pad(x, (edge, n * hop + edge - len(x)))).float() * 32768
        out = []
        for i in range(n):
            out.append(self.segment(y[i * hop:i * hop + win])[edge:edge + hop])
            if progress:
                progress(i + 1, n)
        return (torch.cat(out)[:len(x)] / 32768).numpy()


# --------------------------------------------------------------------------------------------------------- LavaSR
class ConvNeXt(nn.Module):
    def __init__(self, dim, inner):
        super().__init__()
        self.dwconv = nn.Conv1d(dim, dim, 7, padding=3, groups=dim)
        self.norm = nn.LayerNorm(dim, eps=1e-6)
        self.pwconv1 = nn.Linear(dim, inner)
        self.pwconv2 = nn.Linear(inner, dim)
        self.gamma = nn.Parameter(torch.ones(dim))

    def forward(self, x):
        y = self.norm(self.dwconv(x).transpose(1, 2))
        return x + (self.gamma * self.pwconv2(F.gelu(self.pwconv1(y)))).transpose(1, 2)


class Backbone(nn.Module):
    def __init__(self, n_in=80, dim=512, inner=1536, layers=8):
        super().__init__()
        self.embed = nn.Conv1d(n_in, dim, 7, padding=3)
        self.norm = nn.LayerNorm(dim, eps=1e-6)
        self.convnext = nn.ModuleList(ConvNeXt(dim, inner) for _ in range(layers))
        self.final_layer_norm = nn.LayerNorm(dim, eps=1e-6)

    def forward(self, x):
        x = self.norm(self.embed(x).transpose(1, 2)).transpose(1, 2)
        for b in self.convnext:
            x = b(x)
        return self.final_layer_norm(x.transpose(1, 2))


class Lava(nn.Module):
    N, HOP = 2048, 512

    def __init__(self, weights):
        super().__init__()
        self.backbone = Backbone()
        self.out = nn.Linear(512, self.N + 2)
        st = torch.load(weights, map_location="cpu", weights_only=True)
        self.window = st["feature_extractor.mel_spec.spectrogram.window"]
        self.fb = st["feature_extractor.mel_spec.mel_scale.fb"]
        self.backbone.load_state_dict({k[9:]: v for k, v in st.items() if k.startswith("backbone.")})
        self.out.load_state_dict({k[9:]: v for k, v in st.items() if k.startswith("head.out.")})
        self.eval()

    @torch.inference_mode()
    def forward(self, x: np.ndarray, cutoff: float) -> np.ndarray:
        """The input up to `cutoff` Hz is returned as it was; above it - the network's top."""
        w = torch.from_numpy(x).float()[None]
        pad = (self.N - self.HOP) // 2
        s = torch.stft(F.pad(w, (pad, pad), mode="reflect"), self.N, self.HOP, self.N, window=self.window, center=False,
                       return_complex=True).abs()
        mag, ph = self.out(self.backbone(torch.log((s.transpose(1, 2) @ self.fb).clamp(min=1e-5)).transpose(1, 2))
                           ).transpose(1, 2).chunk(2, dim=1)
        fr = torch.fft.irfft(torch.polar(mag.exp().clamp(max=1e3), ph), self.N, dim=1) * self.window[None, :, None]
        size = (1, (fr.shape[-1] - 1) * self.HOP + self.N)
        y = F.fold(fr, size, (1, self.N), stride=(1, self.HOP))[:, 0, 0, pad:-pad]
        env = F.fold((self.window ** 2)[None, :, None].expand(1, -1, fr.shape[-1]), size, (1, self.N),
                     stride=(1, self.HOP))[:, 0, 0, pad:-pad]
        y = (y / env.clamp(min=1e-8))[0]
        n = len(x)
        top = np.fft.rfft(F.pad(y[:n], (0, n - min(n, len(y)))).numpy())
        low = np.fft.rfft(x)
        t = np.clip((np.fft.rfftfreq(n, 1 / SR) - cutoff) / 500 + .5, 0, 1)
        t = t * t * (3 - 2 * t)
        return np.fft.irfft(low + (top - low) * t, n).astype("float32")
