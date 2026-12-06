#!/usr/bin/env python3
"""cover_qc.py — Multi-platform Cover / Thumbnail Machine QC & Light/Dark Feed Simulator.

Zero heavy dependencies: Python 3.10+ stdlib + Pillow (PIL).
Produces:
  1. Single-cover visual audit sheet (--out):
     - Pixel-accurate UI occlusion hazard & safe-zone overlay (YouTube / Bilibili / Xiaohongshu / Douyin / WeChat 4:3)
     - True-scale 180px squint card + 0.5-second peripheral blur test
     - Realistic Light-Mode (#FFFFFF) & Dark-Mode (#0F0F0F) multi-card feed walls with competitor neighbors & platform chrome
  2. Multi-cover channel profile grid audit (--grid-out):
     - 3-column profile wall preview (auto-applies Douyin center 3:4 grid crop on 9:16 covers)
     - Pairwise focal similarity scan to catch static-template fatigue (Lock-Shell-Swap-Soul gate)
  3. 6 objective machine gates (C0..C5) printed to stdout and optionally saved via --json.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:
    print("ERROR: Pillow is required. Install with: pip install pillow", file=sys.stderr)
    sys.exit(2)


# ---------------------------------------------------------------------------
# Platform Geometry Specs (Normalized 0..1 coordinates: x0, y0, x1, y1)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HazardZone:
    x0: float
    y0: float
    x1: float
    y1: float
    label: str
    is_ui_overlay: bool = True  # False for pure crop-bleed zones (e.g. Douyin 9:16 outer bands)


@dataclass(frozen=True)
class PlatformSpec:
    key: str
    display_name: str
    target_ratio: float
    min_w: int
    min_h: int
    max_bytes: int | None
    safe_box: tuple[float, float, float, float]
    crop_box: tuple[float, float, float, float] | None  # e.g. Douyin center 3:4 profile grid crop
    hazards: tuple[HazardZone, ...]


PLATFORMS: dict[str, PlatformSpec] = {
    "youtube": PlatformSpec(
        key="youtube",
        display_name="YouTube 16:9",
        target_ratio=16.0 / 9.0,
        min_w=1280,
        min_h=720,
        max_bytes=2 * 1024 * 1024,
        safe_box=(0.05, 0.06, 0.95, 0.80),
        crop_box=None,
        hazards=(
            HazardZone(0.78, 0.82, 0.99, 0.98, "Duration Pill", True),
        ),
    ),
    "bilibili": PlatformSpec(
        key="bilibili",
        display_name="Bilibili 16:9",
        target_ratio=16.0 / 9.0,
        min_w=1280,
        min_h=720,
        max_bytes=None,
        safe_box=(0.05, 0.08, 0.95, 0.72),
        crop_box=None,
        hazards=(
            HazardZone(0.00, 0.78, 1.00, 1.00, "Bottom 22% Scrim (Views/Danmaku/Duration)", True),
            HazardZone(0.78, 0.00, 0.99, 0.15, "Top-Right System Badge", True),
        ),
    ),
    "xiaohongshu": PlatformSpec(
        key="xiaohongshu",
        display_name="Xiaohongshu 3:4",
        target_ratio=3.0 / 4.0,
        min_w=900,
        min_h=1200,
        max_bytes=None,
        safe_box=(0.06, 0.08, 0.94, 0.86),
        crop_box=None,
        hazards=(
            HazardZone(0.85, 0.02, 0.98, 0.10, "Media Icon", True),
            HazardZone(0.00, 0.88, 1.00, 1.00, "Bottom 12% Buffer", True),
        ),
    ),
    "douyin": PlatformSpec(
        key="douyin",
        display_name="Douyin 9:16 (3:4 Grid)",
        target_ratio=9.0 / 16.0,
        min_w=1080,
        min_h=1920,
        max_bytes=None,
        safe_box=(0.08, 0.25, 0.92, 0.74),
        crop_box=(0.00, 0.125, 1.00, 0.875),
        hazards=(
            HazardZone(0.00, 0.00, 1.00, 0.125, "Outside 3:4 Grid (Top Bleed)", False),
            HazardZone(0.00, 0.875, 1.00, 1.00, "Outside 3:4 Grid (Bottom Bleed)", False),
            HazardZone(0.00, 0.125, 0.34, 0.24, "Top-Left Pin/Co-Create Badge", True),
            HazardZone(0.00, 0.75, 1.00, 0.875, "Likes & Watched Overlay", True),
        ),
    ),
    "wechat4x3": PlatformSpec(
        key="wechat4x3",
        display_name="WeChat 4:3 Share Card",
        target_ratio=4.0 / 3.0,
        min_w=1200,
        min_h=900,
        max_bytes=None,
        safe_box=(0.07, 0.08, 0.93, 0.82),
        crop_box=None,
        hazards=(
            HazardZone(0.78, 0.82, 0.98, 0.97, "Duration Badge", True),
        ),
    ),
}


def infer_platform(w: int, h: int) -> str:
    ratio = w / max(h, 1)
    if ratio >= 1.55:
        return "bilibili"
    if ratio >= 1.15:
        return "wechat4x3"
    if ratio >= 0.66:
        return "xiaohongshu"
    return "douyin"


# ---------------------------------------------------------------------------
# Font Helpers (Cross-platform CJK support without hardcoded user paths)
# ---------------------------------------------------------------------------

_FONT_CACHE: dict[tuple[int, bool], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}

CJK_BOLD_CANDIDATES = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf",
]

CJK_REG_CANDIDATES = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "C:/Windows/Fonts/msyh.ttc",
]


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    candidates = CJK_BOLD_CANDIDATES if bold else CJK_REG_CANDIDATES
    for path in candidates:
        if os.path.exists(path):
            try:
                f = ImageFont.truetype(path, size=size)
                _FONT_CACHE[key] = f
                return f
            except Exception:
                continue
    f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_width: int, max_lines: int = 2) -> list[str]:
    if not text:
        return []
    lines: list[str] = []
    cur = ""
    for ch in text:
        cand = cur + ch
        bbox = draw.textbbox((0, 0), cand, font=font)
        if bbox[2] - bbox[0] <= max_width or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = ch
            if len(lines) >= max_lines - 1:
                break
    if cur and len(lines) < max_lines:
        # Handle remaining text truncation on last line
        idx = sum(len(l) for l in lines)
        rem = text[idx:]
        line = ""
        for ch in rem:
            cand = line + ch
            bbox = draw.textbbox((0, 0), cand + "…", font=font)
            if bbox[2] - bbox[0] <= max_width:
                line = cand
            else:
                line = line + "…"
                break
        lines.append(line if line else rem[:6])
    return lines


def draw_dashed_rect(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    color: tuple[int, int, int, int] | tuple[int, int, int],
    width: int = 2,
    dash: int = 10,
    gap: int = 6,
) -> None:
    x0, y0, x1, y1 = box
    # Top & bottom
    x = x0
    while x < x1:
        nx = min(x + dash, x1)
        draw.line([(x, y0), (nx, y0)], fill=color, width=width)
        draw.line([(x, y1), (nx, y1)], fill=color, width=width)
        x += dash + gap
    # Left & right
    y = y0
    while y < y1:
        ny = min(y + dash, y1)
        draw.line([(x0, y), (x0, ny)], fill=color, width=width)
        draw.line([(x1, y), (x1, ny)], fill=color, width=width)
        y += dash + gap


# ---------------------------------------------------------------------------
# Quantitative Machine Gates (C0..C5)
# ---------------------------------------------------------------------------

@dataclass
class GateResult:
    gate: str
    status: str  # PASS | NOTE | WARN | FAIL
    summary: str
    metrics: dict[str, Any]


def _luma_stats(img_l: Image.Image) -> tuple[float, float, int, int]:
    data = list(img_l.getdata())
    if not data:
        return 0.0, 0.0, 0, 0
    mean_v = sum(data) / len(data)
    var_v = sum((x - mean_v) ** 2 for x in data) / len(data)
    std_v = math.sqrt(var_v)
    sd = sorted(data)
    p05 = sd[int(0.05 * (len(sd) - 1))]
    p95 = sd[int(0.95 * (len(sd) - 1))]
    return mean_v, std_v, p05, p95


def eval_single_cover(img_path: Path, spec: PlatformSpec) -> tuple[Image.Image, list[GateResult]]:
    file_size = img_path.stat().st_size
    im_raw = Image.open(img_path)
    im = im_raw.convert("RGB")
    w, h = im.size
    ratio = w / max(h, 1)
    results: list[GateResult] = []

    # C0: Spec, resolution, aspect ratio, file size
    ratio_diff = abs(ratio - spec.target_ratio)
    c0_issues: list[str] = []
    c0_status = "PASS"
    if ratio_diff > 0.045:
        c0_status = "FAIL"
        c0_issues.append(f"ratio {ratio:.3f} != target {spec.target_ratio:.3f}")
    elif ratio_diff > 0.025:
        c0_status = "WARN"
        c0_issues.append(f"ratio drift {ratio:.3f} vs {spec.target_ratio:.3f}")
    if w < spec.min_w or h < spec.min_h:
        c0_status = "WARN" if c0_status == "PASS" else c0_status
        c0_issues.append(f"low res {w}x{h} < {spec.min_w}x{spec.min_h}")
    if spec.max_bytes and file_size > spec.max_bytes:
        c0_status = "FAIL"
        c0_issues.append(f"size {file_size / (1024*1024):.2f}MB > {spec.max_bytes / (1024*1024):.1f}MB limit")
    if img_path.suffix.lower() in (".jpg", ".jpeg"):
        if c0_status == "PASS":
            c0_status = "NOTE"
        c0_issues.append("lossy JPG input (prefer PNG for final export)")

    results.append(
        GateResult(
            gate="C0_spec_and_ratio",
            status=c0_status,
            summary="; ".join(c0_issues) if c0_issues else f"{w}x{h} ({ratio:.3f}), {file_size/1024:.0f}KB OK",
            metrics={
                "width": w,
                "height": h,
                "ratio": round(ratio, 4),
                "target_ratio": round(spec.target_ratio, 4),
                "bytes": file_size,
                "format": img_path.suffix.lower(),
            },
        )
    )

    # C1: Light / Dark Feed Edge Bleed (outer 3% border strips)
    # For Douyin 9:16, evaluate edges of the center 3:4 profile crop (where feed chrome touches!)
    edge_img = im
    if spec.crop_box is not None:
        cx0, cy0, cx1, cy1 = spec.crop_box
        edge_img = im.crop((int(cx0 * w), int(cy0 * h), int(cx1 * w), int(cy1 * h)))
    ew, eh = edge_img.size
    el = edge_img.resize((min(360, ew), max(1, int(min(360, ew) * eh / max(ew, 1)))), Image.Resampling.BILINEAR).convert("L")
    sw, sh = el.size
    bw = max(4, int(sw * 0.03))
    bh = max(4, int(sh * 0.03))
    strips = {
        "top": el.crop((0, 0, sw, bh)),
        "bottom": el.crop((0, sh - bh, sw, sh)),
        "left": el.crop((0, 0, bw, sh)),
        "right": el.crop((sw - bw, 0, sw, sh)),
    }
    edge_means: dict[str, float] = {}
    light_bleed_sides = 0
    dark_bleed_sides = 0
    for name, strip in strips.items():
        m, s, _, _ = _luma_stats(strip)
        edge_means[name] = round(m, 1)
        if m > 238 and s < 18:
            light_bleed_sides += 1
        if m < 18 and s < 18:
            dark_bleed_sides += 1

    c1_status = "PASS"
    c1_msgs: list[str] = []
    if light_bleed_sides >= 3:
        c1_status = "WARN"
        c1_msgs.append(f"LIGHT_EDGE_BLEED ({light_bleed_sides}/4 pure-white edges may dissolve on #FFFFFF feed)")
    if dark_bleed_sides >= 3:
        c1_status = "WARN"
        c1_msgs.append(f"DARK_EDGE_BLEED ({dark_bleed_sides}/4 pitch-black edges may dissolve on #0F0F0F feed)")

    results.append(
        GateResult(
            gate="C1_light_dark_edge_bleed",
            status=c1_status,
            summary="; ".join(c1_msgs) if c1_msgs else f"Edges cleanly separated (means: {edge_means})",
            metrics={
                "edge_means": edge_means,
                "light_bleed_sides": light_bleed_sides,
                "dark_bleed_sides": dark_bleed_sides,
            },
        )
    )

    # C2: UI Hazard Activity (max-RGB sharp edge density inside platform UI occlusion overlays)
    norm_w = 360
    norm_h = max(1, int(round(norm_w * h / max(w, 1))))
    rgb_360 = im.resize((norm_w, norm_h), Image.Resampling.LANCZOS)
    edges_rgb = rgb_360.filter(ImageFilter.FIND_EDGES)
    er, eg, eb = edges_rgb.split()
    edges_max = Image.new("L", (norm_w, norm_h))
    edges_max.putdata([max(r, g, b) for r, g, b in zip(er.getdata(), eg.getdata(), eb.getdata())])

    def _edge_density(box: tuple[float, float, float, float]) -> float:
        bx0 = max(2, int(box[0] * norm_w))
        by0 = max(2, int(box[1] * norm_h))
        bx1 = min(norm_w - 2, int(box[2] * norm_w))
        by1 = min(norm_h - 2, int(box[3] * norm_h))
        if bx1 <= bx0 or by1 <= by0:
            return 0.0
        sub = list(edges_max.crop((bx0, by0, bx1, by1)).getdata())
        return sum(1 for v in sub if v > 70) / max(len(sub), 1)

    safe_density = _edge_density(spec.safe_box)
    hazard_scores: dict[str, float] = {}
    flagged_hazards: list[str] = []
    for hz in spec.hazards:
        if not hz.is_ui_overlay:
            continue
        hd = _edge_density((hz.x0, hz.y0, hz.x1, hz.y1))
        hazard_scores[hz.label] = round(hd, 3)
        if hd >= 0.055 and hd >= safe_density * 0.65:
            flagged_hazards.append(f"{hz.label} (edge={hd:.2f} vs safe={safe_density:.2f})")

    c2_status = "WARN" if flagged_hazards else "PASS"
    results.append(
        GateResult(
            gate="C2_ui_hazard_activity",
            status=c2_status,
            summary=(
                "High crisp-stroke density inside UI occlusion zone — verify no text/key face clipped: "
                + "; ".join(flagged_hazards)
                if flagged_hazards
                else f"UI occlusion zones low-risk (safe_edge={safe_density:.2f})"
            ),
            metrics={"safe_edge_density": round(safe_density, 3), "hazards": hazard_scores},
        )
    )

    # C3: 180px Mobile Squint Clarity & Clutter
    sq_w = 180
    sq_h = max(1, int(round(sq_w * h / max(w, 1))))
    sq_gray = im.resize((sq_w, sq_h), Image.Resampling.LANCZOS).convert("L")
    sq_mean, sq_std, p05, p95 = _luma_stats(sq_gray)
    dyn_range = p95 - p05
    sq_edges = sq_gray.filter(ImageFilter.FIND_EDGES)
    # Trim 2px outer border noise from FIND_EDGES
    sq_inner = list(sq_edges.crop((2, 2, sq_w - 2, max(3, sq_h - 2))).getdata())
    clutter_ratio = sum(1 for v in sq_inner if v > 48) / max(len(sq_inner), 1)

    c3_status = "PASS"
    c3_issues: list[str] = []
    if dyn_range < 95:
        c3_status = "WARN"
        c3_issues.append(f"LOW_SQUINT_CONTRAST (p95-p05={dyn_range} < 95)")
    if clutter_ratio > 0.44:
        c3_status = "WARN"
        c3_issues.append(f"HIGH_CLUTTER_AT_180PX (edge={clutter_ratio:.2f} > 0.44)")
    elif clutter_ratio < 0.025:
        c3_status = "NOTE" if c3_status == "PASS" else c3_status
        c3_issues.append(f"ULTRA_MINIMAL_AT_180PX (edge={clutter_ratio:.3f}; verify strong hook/counter-programming)")

    results.append(
        GateResult(
            gate="C3_squint_clarity_and_clutter",
            status=c3_status,
            summary="; ".join(c3_issues) if c3_issues else f"180px dynamic_range={dyn_range}, clutter={clutter_ratio:.2f} OK",
            metrics={
                "p05": p05,
                "p95": p95,
                "dynamic_range": dyn_range,
                "luma_mean": round(sq_mean, 1),
                "luma_std": round(sq_std, 1),
                "clutter_ratio_180px": round(clutter_ratio, 3),
            },
        )
    )

    # C4: Focal Dominance (3x3 energy concentration at 180px)
    cell_energies: list[float] = []
    iw, ih = sq_w - 4, max(3, sq_h - 4)
    inner_edge_img = sq_edges.crop((2, 2, sq_w - 2, max(3, sq_h - 2)))
    for r in range(3):
        for c in range(3):
            cx0, cx1 = int(c * iw / 3), int((c + 1) * iw / 3)
            cy0, cy1 = int(r * ih / 3), int((r + 1) * ih / 3)
            vals = list(inner_edge_img.crop((cx0, cy0, max(cx0 + 1, cx1), max(cy0 + 1, cy1))).getdata())
            cell_energies.append(sum(vals) / max(len(vals), 1))
    total_e = sum(cell_energies) or 1.0
    top3_share = sum(sorted(cell_energies, reverse=True)[:3]) / total_e
    c4_status = "PASS"
    c4_msg = f"Focal concentration top3/9={top3_share:.2f} (clear hierarchy)"
    if top3_share < 0.41:
        c4_status = "WARN"
        c4_msg = f"FLAT_UNIFORM_WEIGHT (top3/9={top3_share:.2f} < 0.41 — frame energy spread too evenly like a flyer)"
    elif top3_share < 0.45:
        c4_status = "NOTE"
        c4_msg = f"Moderate focal spread (top3/9={top3_share:.2f})"

    results.append(
        GateResult(
            gate="C4_focal_dominance",
            status=c4_status,
            summary=c4_msg,
            metrics={"top3_cell_energy_share": round(top3_share, 3)},
        )
    )

    return im, results


# ---------------------------------------------------------------------------
# Multi-Cover Profile Grid Rhythm & Fatigue Gate (C5)
# ---------------------------------------------------------------------------

def _pearson(a: list[float], b: list[float]) -> float:
    n = len(a)
    if n == 0:
        return 0.0
    ma = sum(a) / n
    mb = sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = math.sqrt(sum((x - ma) ** 2 for x in a))
    db = math.sqrt(sum((y - mb) ** 2 for y in b))
    if da < 1e-6 or db < 1e-6:
        return 0.0
    return num / (da * db)


def eval_grid_rhythm(images: list[Image.Image], spec: PlatformSpec) -> GateResult:
    """Measure focal-zone structural similarity across episodes to enforce Lock-Shell-Swap-Soul."""
    full_vecs: list[list[float]] = []
    focal_vecs: list[list[float]] = []
    for im in images:
        work = im
        if spec.crop_box is not None:
            w, h = im.size
            cx0, cy0, cx1, cy1 = spec.crop_box
            work = im.crop((int(cx0 * w), int(cy0 * h), int(cx1 * w), int(cy1 * h)))
        g = work.resize((96, 96), Image.Resampling.BILINEAR).convert("L")
        full_vecs.append([float(v) for v in g.getdata()])
        # Focal zone = lower/mid 65% excluding top header shell
        fg = g.crop((8, 28, 88, 90))
        focal_vecs.append([float(v) for v in fg.getdata()])

    focal_corrs: list[float] = []
    focal_maes: list[float] = []
    full_corrs: list[float] = []
    for i in range(len(images)):
        for j in range(i + 1, len(images)):
            focal_corrs.append(_pearson(focal_vecs[i], focal_vecs[j]))
            focal_maes.append(
                sum(abs(x - y) for x, y in zip(focal_vecs[i], focal_vecs[j])) / len(focal_vecs[i])
            )
            full_corrs.append(_pearson(full_vecs[i], full_vecs[j]))

    med_focal_corr = statistics.median(focal_corrs) if focal_corrs else 0.0
    med_focal_mae = statistics.median(focal_maes) if focal_maes else 0.0
    med_full_corr = statistics.median(full_corrs) if full_corrs else 0.0

    status = "PASS"
    msg = (
        f"Healthy Lock-Shell-Swap-Soul balance (median focal corr={med_focal_corr:.2f}, "
        f"MAE={med_focal_mae:.1f}/255, full corr={med_full_corr:.2f})"
    )
    if med_focal_corr > 0.85 or med_focal_mae < 16.0:
        status = "WARN"
        msg = (
            f"STATIC_TEMPLATE_FATIGUE: focal visuals too identical across episodes "
            f"(focal corr={med_focal_corr:.2f}, MAE={med_focal_mae:.1f}/255) — swap hero visual each episode!"
        )
    elif med_full_corr < 0.06 and med_focal_mae > 72.0:
        status = "NOTE"
        msg = (
            f"LOW_FAMILY_COHESION: full-frame correlation very low ({med_full_corr:.2f}) — "
            f"verify typography/color shell still reads as one channel"
        )

    return GateResult(
        gate="C5_grid_family_rhythm",
        status=status,
        summary=msg,
        metrics={
            "count": len(images),
            "median_focal_corr": round(med_focal_corr, 3),
            "median_focal_mae": round(med_focal_mae, 2),
            "median_full_corr": round(med_full_corr, 3),
        },
    )


# ---------------------------------------------------------------------------
# Visual Renderers (Overlay + 180px Squint + Light/Dark Feed Simulators)
# ---------------------------------------------------------------------------

def render_safe_overlay(im: Image.Image, spec: PlatformSpec, target_h: int = 440) -> Image.Image:
    w, h = im.size
    target_w = max(1, int(round(target_h * w / max(h, 1))))
    base = im.resize((target_w, target_h), Image.Resampling.LANCZOS).convert("RGBA")
    overlay = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = load_font(12, bold=True)

    # Draw hazard zones
    for hz in spec.hazards:
        x0, y0 = int(hz.x0 * target_w), int(hz.y0 * target_h)
        x1, y1 = int(hz.x1 * target_w), int(hz.y1 * target_h)
        fill = (225, 35, 35, 88) if hz.is_ui_overlay else (40, 40, 50, 115)
        border = (255, 70, 70, 230) if hz.is_ui_overlay else (180, 180, 200, 180)
        draw.rectangle([x0, y0, x1, y1], fill=fill)
        draw_dashed_rect(draw, (x0, y0, max(x0 + 1, x1 - 1), max(y0 + 1, y1 - 1)), border, width=2, dash=8, gap=5)
        # Compact label
        lbl = hz.label
        tb = draw.textbbox((0, 0), lbl, font=font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        lx = min(max(x0 + 4, 4), max(4, target_w - tw - 8))
        ly = min(max(y0 + 4, 4), max(4, target_h - th - 8))
        draw.rectangle([lx - 2, ly - 1, lx + tw + 3, ly + th + 2], fill=(20, 20, 24, 190))
        draw.text((lx, ly), lbl, fill=(255, 220, 220, 255), font=font)

    # Draw Douyin 3:4 profile grid box if present
    if spec.crop_box is not None:
        cx0, cy0, cx1, cy1 = [int(v * d) for v, d in zip(spec.crop_box, (target_w, target_h, target_w, target_h))]
        draw_dashed_rect(draw, (cx0 + 1, cy0, cx1 - 2, cy1), (0, 220, 255, 240), width=2, dash=12, gap=6)

    # Draw safe text zone (green dashed)
    sx0, sy0, sx1, sy1 = [int(v * d) for v, d in zip(spec.safe_box, (target_w, target_h, target_w, target_h))]
    draw_dashed_rect(draw, (sx0, sy0, sx1, sy1), (46, 229, 130, 245), width=2, dash=10, gap=6)
    safe_lbl = "SAFE TEXT ZONE"
    tb = draw.textbbox((0, 0), safe_lbl, font=font)
    draw.rectangle([sx0 + 4, sy0 + 4, sx0 + (tb[2] - tb[0]) + 10, sy0 + (tb[3] - tb[1]) + 8], fill=(12, 95, 52, 210))
    draw.text((sx0 + 7, sy0 + 5), safe_lbl, fill=(225, 255, 238, 255), font=font)

    return Image.alpha_composite(base, overlay).convert("RGB")


def make_synthetic_neighbor(kind: str, w: int, h: int) -> Image.Image:
    """Create realistic distraction cards (busy bright / dark dramatic / cluttered flyer) to test scroll pop."""
    im = Image.new("RGB", (w, h), (240, 240, 240))
    d = ImageDraw.Draw(im)
    f_big = load_font(max(13, min(int(h * 0.13), int(w * 0.135))), bold=True)
    f_sm = load_font(max(9, min(int(h * 0.065), int(w * 0.065))), bold=False)

    if kind == "busy_bright":
        # Warm cluttered lifestyle/tutorial card
        for y in range(h):
            t = y / max(h - 1, 1)
            c = (int(248 - 22 * t), int(236 - 30 * t), int(210 - 25 * t))
            d.line([(0, y), (w, y)], fill=c)
        d.rounded_rectangle([int(w * 0.08), int(h * 0.42), int(w * 0.92), int(h * 0.88)], radius=8, fill=(255, 255, 255), outline=(210, 195, 170), width=2)
        for idx in range(4):
            yy = int(h * (0.48 + idx * 0.09))
            d.rectangle([int(w * 0.14), yy, int(w * (0.82 - idx * 0.06)), yy + max(4, int(h * 0.04))], fill=(215, 220, 230))
        d.text((int(w * 0.08), int(h * 0.12)), "效率工具合集", fill=(30, 35, 48), font=f_big)
        d.text((int(w * 0.08), int(h * 0.30)), "保姆级教程 2026", fill=(215, 65, 45), font=f_sm)

    elif kind == "dark_drama":
        # High-contrast dark competitor card
        for y in range(h):
            t = y / max(h - 1, 1)
            c = (int(18 + 20 * t), int(22 + 12 * t), int(34 + 18 * t))
            d.line([(0, y), (w, y)], fill=c)
        # Dramatic glowing orb + angled bar
        d.ellipse([int(w * 0.48), int(h * 0.22), int(w * 0.94), int(h * 0.84)], fill=(175, 42, 32))
        d.ellipse([int(w * 0.56), int(h * 0.32), int(w * 0.86), int(h * 0.74)], fill=(240, 120, 48))
        d.text((int(w * 0.07), int(h * 0.16)), "彻底变天", fill=(255, 224, 64), font=f_big)
        d.text((int(w * 0.07), int(h * 0.36)), "深度复盘", fill=(245, 245, 250), font=f_big)

    else:
        # Cluttered screenshot / tech blue card
        d.rectangle([0, 0, w, h], fill=(235, 242, 250))
        d.rectangle([0, 0, w, int(h * 0.26)], fill=(30, 82, 195))
        d.text((int(w * 0.07), int(h * 0.06)), "实测对比", fill=(255, 255, 255), font=f_big)
        # Mock chart bars
        cols = [(52, 130, 246), (16, 185, 129), (245, 158, 11), (239, 68, 68)]
        for i, col in enumerate(cols):
            bx0 = int(w * (0.10 + i * 0.21))
            bx1 = bx0 + int(w * 0.14)
            bh_val = int(h * (0.25 + (i % 3) * 0.15))
            d.rectangle([bx0, h - bh_val - int(h * 0.10), bx1, h - int(h * 0.10)], fill=col)

    return im


def apply_platform_chrome(
    thumb: Image.Image,
    spec: PlatformSpec,
    duration: str,
    is_target: bool,
    dark_mode: bool,
) -> Image.Image:
    """Apply authentic platform overlays (scrims, duration pill, badges, rounded corners) onto thumbnail."""
    w, h = thumb.size
    base = thumb.convert("RGBA")
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    f_tiny = load_font(max(10, int(w * 0.052)), bold=True)
    f_xs = load_font(max(9, int(w * 0.046)), bold=False)

    if spec.key == "bilibili":
        # Bottom 22% full-width dark gradient scrim
        scrim_h = int(h * 0.24)
        for dy in range(scrim_h):
            alpha = int(185 * (dy / max(scrim_h - 1, 1)) ** 1.3)
            d.line([(0, h - scrim_h + dy), (w, h - scrim_h + dy)], fill=(0, 0, 0, alpha))
        # Vector play triangle (avoids missing Unicode glyphs across CJK fonts)
        px0, py0 = int(w * 0.04), h - int(h * 0.125)
        pr = max(4, int(w * 0.02))
        d.polygon([(px0, py0), (px0, py0 + pr * 2), (px0 + int(pr * 1.8), py0 + pr)], fill=(255, 255, 255, 235))
        d.text((px0 + int(pr * 2.6), h - int(h * 0.14)), "48.2万   弹 1640", fill=(255, 255, 255, 235), font=f_xs)
        tb = d.textbbox((0, 0), duration, font=f_xs)
        d.text((w - (tb[2] - tb[0]) - int(w * 0.04), h - int(h * 0.14)), duration, fill=(255, 255, 255, 240), font=f_xs)
        if not is_target:
            # Show occasional top-right system pill on feed
            pw, ph = int(w * 0.18), int(h * 0.12)
            d.rounded_rectangle([w - pw - 6, 6, w - 6, 6 + ph], radius=3, fill=(251, 114, 153, 230))
            d.text((w - pw - 2, 7), "合作", fill=(255, 255, 255, 255), font=f_xs)

    elif spec.key == "youtube":
        tb = d.textbbox((0, 0), duration, font=f_tiny)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        pad_x, pad_y = 6, 3
        rx1, ry1 = w - 6, h - 6
        rx0, ry0 = rx1 - tw - pad_x * 2, ry1 - th - pad_y * 2
        d.rounded_rectangle([rx0, ry0, rx1, ry1], radius=4, fill=(0, 0, 0, 215))
        d.text((rx0 + pad_x, ry0 + pad_y - 1), duration, fill=(255, 255, 255, 250), font=f_tiny)

    elif spec.key == "douyin":
        # Bottom gradient + vector heart likes + top-left pin badge on target to stress-test occlusion!
        scrim_h = int(h * 0.18)
        for dy in range(scrim_h):
            alpha = int(170 * (dy / max(scrim_h - 1, 1)))
            d.line([(0, h - scrim_h + dy), (w, h - scrim_h + dy)], fill=(0, 0, 0, alpha))
        hx, hy = int(w * 0.06), h - int(h * 0.095)
        hr = max(3, int(w * 0.016))
        d.ellipse([hx, hy, hx + hr * 2, hy + hr * 2], fill=(255, 255, 255, 240))
        d.ellipse([hx + hr * 2 - 1, hy, hx + hr * 4 - 1, hy + hr * 2], fill=(255, 255, 255, 240))
        d.polygon([(hx, hy + hr + 1), (hx + hr * 4 - 1, hy + hr + 1), (hx + hr * 2, hy + hr * 4)], fill=(255, 255, 255, 240))
        d.text((hx + hr * 5, h - int(h * 0.11)), "2.4万", fill=(255, 255, 255, 245), font=f_tiny)
        if is_target:
            pw, ph = int(w * 0.24), int(h * 0.09)
            d.rounded_rectangle([6, 6, 6 + pw, 6 + ph], radius=3, fill=(250, 206, 21, 240))
            d.text((10, 7), "置顶", fill=(20, 20, 20, 255), font=f_xs)

    elif spec.key == "xiaohongshu":
        # Small top-right play icon circle
        r = max(8, int(w * 0.065))
        cx, cy = w - r - 6, r + 6
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(0, 0, 0, 120))
        d.polygon([(cx - r // 3, cy - r // 2), (cx - r // 3, cy + r // 2), (cx + r // 2, cy)], fill=(255, 255, 255, 235))

    elif spec.key == "wechat4x3":
        tb = d.textbbox((0, 0), duration, font=f_xs)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        d.rounded_rectangle([w - tw - 14, h - th - 10, w - 5, h - 4], radius=3, fill=(0, 0, 0, 185))
        d.text((w - tw - 10, h - th - 9), duration, fill=(255, 255, 255, 245), font=f_xs)

    comp = Image.alpha_composite(base, ov).convert("RGB")
    # Apply subtle card corner radius matching real mobile feeds
    bg_col = (15, 15, 15) if dark_mode else (255, 255, 255)
    radius = 8 if spec.key in ("youtube", "bilibili", "xiaohongshu") else 4
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    out = Image.new("RGB", (w, h), bg_col)
    out.paste(comp, (0, 0), mask)
    return out


def render_feed_strip(
    target_im: Image.Image,
    spec: PlatformSpec,
    title: str,
    duration: str,
    dark_mode: bool,
    card_w: int = 230,
) -> Image.Image:
    """Render a 4-card Light or Dark realistic platform feed wall with the target cover at slot #2."""
    bg = (15, 15, 15) if dark_mode else (255, 255, 255)
    text_col = (242, 242, 245) if dark_mode else (20, 22, 28)
    sub_col = (152, 156, 165) if dark_mode else (115, 120, 130)
    border_col = (44, 46, 52) if dark_mode else (228, 230, 236)

    # For Douyin, profile grid displays center 3:4 crop!
    work_im = target_im
    disp_ratio = spec.target_ratio
    if spec.key == "douyin" and spec.crop_box is not None:
        w, h = target_im.size
        cx0, cy0, cx1, cy1 = spec.crop_box
        work_im = target_im.crop((int(cx0 * w), int(cy0 * h), int(cx1 * w), int(cy1 * h)))
        disp_ratio = 3.0 / 4.0

    card_h = max(1, int(round(card_w / disp_ratio)))
    pad = 16
    gap = 16
    header_h = 30
    meta_h = 22 if spec.key == "douyin" else 64
    total_w = pad * 2 + card_w * 4 + gap * 3
    total_h = header_h + pad + card_h + meta_h + pad

    canvas = Image.new("RGB", (total_w, total_h), bg)
    draw = ImageDraw.Draw(canvas)
    f_hdr = load_font(14, bold=True)
    f_title = load_font(13, bold=True)
    f_sub = load_font(11, bold=False)

    mode_lbl = f"{'DARK MODE (#0F0F0F)' if dark_mode else 'LIGHT MODE (#FFFFFF)'}  |  {spec.display_name} Simulated Feed ({card_w}px card width)"
    draw.text((pad, 8), mode_lbl, fill=text_col, font=f_hdr)
    draw.line([(pad, header_h), (total_w - pad, header_h)], fill=border_col, width=1)

    cards_spec = [
        ("busy_bright", "2026效率工具全整理：这5个方法让你少走弯路", "邻卡 A · 浅杂乱流", False),
        ("target", title or "（未传 --title，请补充真实标题核查零复读）", "★ TARGET COVER", True),
        ("dark_drama", "深度复盘：短短半年彻底洗牌的底层逻辑是什么？", "邻卡 B · 强暗流", False),
        ("clutter", "实测对比四套方案，看懂真正拉开差距的细节", "邻卡 C · 科技蓝流", False),
    ]

    for idx, (kind, c_title, c_sub, is_target) in enumerate(cards_spec):
        x = pad + idx * (card_w + gap)
        y = header_h + pad
        if is_target:
            raw_thumb = work_im.resize((card_w, card_h), Image.Resampling.LANCZOS)
        else:
            raw_thumb = make_synthetic_neighbor(kind, card_w, card_h)
        styled = apply_platform_chrome(raw_thumb, spec, duration, is_target, dark_mode)
        canvas.paste(styled, (x, y))

        # Subtle highlight indicator below/around target slot label (NOT outlining the image so edge bleed stays honest!)
        ty = y + card_h + 7
        if spec.key == "douyin":
            tag_col = (255, 195, 45) if (is_target and dark_mode) else ((210, 42, 42) if is_target else sub_col)
            draw.text((x + 2, ty), c_sub, fill=tag_col, font=f_sub)
        else:
            lines = wrap_text(draw, c_title, f_title, card_w - 4, max_lines=2)
            for li, line in enumerate(lines):
                draw.text((x + 2, ty + li * 18), line, fill=text_col, font=f_title)
            sub_y = ty + max(1, len(lines)) * 18 + 3
            tag_col = (255, 195, 45) if (is_target and dark_mode) else ((210, 42, 42) if is_target else sub_col)
            draw.text((x + 2, sub_y), c_sub, fill=tag_col, font=f_sub)

    return canvas


def build_single_qc_sheet(
    img_path: Path,
    im: Image.Image,
    spec: PlatformSpec,
    results: list[GateResult],
    title: str,
    duration: str,
    out_path: Path,
) -> None:
    light_strip = render_feed_strip(im, spec, title, duration, dark_mode=False, card_w=230)
    dark_strip = render_feed_strip(im, spec, title, duration, dark_mode=True, card_w=230)
    sheet_w = light_strip.size[0]

    # Top row: safe overlay on left + 180px true-scale squint & peripheral blur on right
    overlay_h = 390 if spec.target_ratio >= 1.0 else 440
    overlay_im = render_safe_overlay(im, spec, target_h=overlay_h)
    if overlay_im.size[0] > int(sheet_w * 0.54):
        scale = (sheet_w * 0.54) / overlay_im.size[0]
        overlay_im = overlay_im.resize(
            (int(overlay_im.size[0] * scale), int(overlay_im.size[1] * scale)),
            Image.Resampling.LANCZOS,
        )

    # Squint panel (true 180px width + blurred peripheral version)
    sq_w = 180
    sq_h = max(1, int(round(sq_w * im.size[1] / max(im.size[0], 1))))
    if sq_h > 250:
        sq_h = 250
        sq_w = max(1, int(round(sq_h * im.size[0] / max(im.size[1], 1))))
    sq_sharp = im.resize((sq_w, sq_h), Image.Resampling.LANCZOS)
    sq_blur = sq_sharp.filter(ImageFilter.GaussianBlur(radius=2.2))

    header_h = 92
    top_row_h = max(overlay_im.size[1], sq_h + 76) + 28
    total_h = header_h + top_row_h + light_strip.size[1] + dark_strip.size[1] + 24

    sheet = Image.new("RGB", (sheet_w, total_h), (24, 26, 32))
    draw = ImageDraw.Draw(sheet)
    f_h1 = load_font(18, bold=True)
    f_h2 = load_font(13, bold=True)
    f_sm = load_font(12, bold=False)

    # Header bar
    draw.text((18, 12), f"COVER QC AUDIT  |  {img_path.name}  ({spec.display_name})", fill=(248, 249, 252), font=f_h1)
    draw.text(
        (18, 37),
        f"Title: {title or '(none)'}    |    Res: {im.size[0]}x{im.size[1]}    |    Duration: {duration}",
        fill=(185, 192, 206),
        font=f_sm,
    )

    # Gate status pills
    px = 18
    py = 60
    pill_colors = {
        "PASS": ((22, 132, 74), (235, 255, 242)),
        "NOTE": ((38, 102, 184), (235, 244, 255)),
        "WARN": ((196, 128, 14), (255, 249, 230)),
        "FAIL": ((196, 36, 36), (255, 238, 238)),
    }
    for gr in results:
        bg_c, fg_c = pill_colors.get(gr.status, ((90, 90, 90), (255, 255, 255)))
        label = f"{gr.gate.split('_')[0]}:{gr.status}"
        tb = draw.textbbox((0, 0), label, font=f_h2)
        pw = (tb[2] - tb[0]) + 16
        draw.rounded_rectangle([px, py, px + pw, py + 23], radius=5, fill=bg_c)
        draw.text((px + 8, py + 3), label, fill=fg_c, font=f_h2)
        px += pw + 8

    # Top row content
    y_top = header_h + 12
    sheet.paste(overlay_im, (18, y_top))

    right_x = 18 + overlay_im.size[0] + 24
    draw.text((right_x, y_top), f"180px TRUE-SCALE SQUINT ({sq_w}x{sq_h}) & 0.5s BLUR", fill=(238, 240, 246), font=f_h2)
    sheet.paste(sq_sharp, (right_x, y_top + 24))
    blur_x = right_x + sq_w + 14
    if blur_x + sq_w <= sheet_w - 14:
        sheet.paste(sq_blur, (blur_x, y_top + 24))
        draw.text((blur_x, y_top + 28 + sq_h), "0.5s Peripheral Blur", fill=(160, 166, 180), font=f_sm)
    draw.text((right_x, y_top + 28 + sq_h), "180px Sharp Squint", fill=(160, 166, 180), font=f_sm)

    # Compact gate diagnostics beneath squint boxes
    diag_y = y_top + 54 + sq_h
    max_diag_w = sheet_w - right_x - 16
    for gr in results:
        if diag_y > header_h + top_row_h - 18:
            break
        col = (120, 235, 165) if gr.status == "PASS" else ((255, 206, 92) if gr.status in ("WARN", "NOTE") else (255, 110, 110))
        line_txt = f"[{gr.status}] {gr.gate}: {gr.summary}"
        lines = wrap_text(draw, line_txt, f_sm, max_diag_w, max_lines=2)
        for ln in lines:
            if diag_y > header_h + top_row_h - 16:
                break
            draw.text((right_x, diag_y), ln, fill=col, font=f_sm)
            diag_y += 16

    # Paste Light & Dark feed strips
    y_light = header_h + top_row_h + 4
    sheet.paste(light_strip, (0, y_light))
    y_dark = y_light + light_strip.size[1] + 8
    sheet.paste(dark_strip, (0, y_dark))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=92)


def build_profile_grid_sheet(
    paths: list[Path],
    images: list[Image.Image],
    spec: PlatformSpec,
    grid_gate: GateResult,
    out_path: Path,
) -> None:
    cols = 3
    n = min(len(images), 9)
    rows = (n + cols - 1) // cols
    disp_ratio = (3.0 / 4.0) if spec.key == "douyin" else spec.target_ratio
    cell_w = 280 if disp_ratio >= 1.0 else 240
    cell_h = max(1, int(round(cell_w / disp_ratio)))
    pad = 16
    gap = 12
    hdr_h = 68

    w = pad * 2 + cols * cell_w + (cols - 1) * gap
    h = hdr_h + pad + rows * (cell_h + 22) + (rows - 1) * gap + pad
    sheet = Image.new("RGB", (w, h), (18, 20, 25))
    draw = ImageDraw.Draw(sheet)
    f_h1 = load_font(16, bold=True)
    f_sm = load_font(12, bold=False)

    draw.text((pad, 12), f"CHANNEL PROFILE GRID AUDIT ({n} covers | {spec.display_name})", fill=(248, 249, 252), font=f_h1)
    col = (120, 235, 165) if grid_gate.status == "PASS" else (255, 206, 92)
    draw.text((pad, 38), f"[{grid_gate.status}] {grid_gate.summary}", fill=col, font=f_sm)

    for idx in range(n):
        r, c = divmod(idx, cols)
        x = pad + c * (cell_w + gap)
        y = hdr_h + pad + r * (cell_h + 22 + gap)
        im = images[idx]
        if spec.key == "douyin" and spec.crop_box is not None:
            iw, ih = im.size
            cx0, cy0, cx1, cy1 = spec.crop_box
            im = im.crop((int(cx0 * iw), int(cy0 * ih), int(cx1 * iw), int(cy1 * ih)))
        thumb = im.resize((cell_w, cell_h), Image.Resampling.LANCZOS)
        styled = apply_platform_chrome(thumb, spec, "10:00", is_target=(idx == 0), dark_mode=True)
        sheet.paste(styled, (x, y))
        draw.text((x + 2, y + cell_h + 4), f"#{idx + 1} {paths[idx].name}", fill=(185, 190, 202), font=f_sm)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=92)


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(
        description="Multi-platform Cover / Thumbnail Machine QC & Light/Dark Feed Simulator"
    )
    ap.add_argument("images", nargs="+", help="One cover image (single audit) or 2..9 covers (adds profile grid fatigue audit)")
    ap.add_argument(
        "--platform",
        choices=["auto", "youtube", "bilibili", "xiaohongshu", "douyin", "wechat4x3"],
        default="auto",
        help="Target platform geometry & feed simulator (default: auto-infer from aspect ratio)",
    )
    ap.add_argument("--title", default="", help="Actual video/note title rendered below the cover in feed walls (to audit zero-duplication)")
    ap.add_argument("--duration", default="10:28", help="Mock duration pill label (default: 10:28)")
    ap.add_argument("--out", default="", help="Output path for single-cover QC visual sheet (e.g. qc/cover_qc.jpg)")
    ap.add_argument("--grid-out", default="", help="Output path for multi-cover 3-column channel grid audit (e.g. qc/profile_grid.jpg)")
    ap.add_argument("--json", dest="json_out", default="", help="Optional JSON path to save full machine gate metrics")
    args = ap.parse_args()

    img_paths = [Path(p) for p in args.images]
    for p in img_paths:
        if not p.exists():
            print(f"ERROR: file not found: {p}", file=sys.stderr)
            return 2

    first_im = Image.open(img_paths[0])
    plat_key = infer_platform(*first_im.size) if args.platform == "auto" else args.platform
    spec = PLATFORMS[plat_key]

    loaded_imgs: list[Image.Image] = []
    per_file_reports: list[dict[str, Any]] = []
    any_fail = False

    print(f"=== Cover QC ({spec.display_name}) ===")
    for p in img_paths:
        im, gates = eval_single_cover(p, spec)
        loaded_imgs.append(im)
        print(f"\n[{p.name}] ({im.size[0]}x{im.size[1]})")
        for g in gates:
            print(f"  {g.status:4s} | {g.gate:30s} | {g.summary}")
            if g.status == "FAIL":
                any_fail = True
        per_file_reports.append({
            "file": str(p),
            "platform": spec.key,
            "gates": [asdict(g) for g in gates],
        })

    # Single-cover visual audit sheet (always for first image if --out specified)
    if args.out:
        first_gates = [GateResult(**g) for g in per_file_reports[0]["gates"]]
        build_single_qc_sheet(
            img_paths[0],
            loaded_imgs[0],
            spec,
            first_gates,
            args.title,
            args.duration,
            Path(args.out),
        )
        print(f"\nSaved single-cover QC sheet: {args.out}")

    # Multi-cover profile grid audit
    grid_gate_dict: dict[str, Any] | None = None
    if len(loaded_imgs) >= 2:
        grid_gate = eval_grid_rhythm(loaded_imgs, spec)
        grid_gate_dict = asdict(grid_gate)
        print(f"\n[PROFILE GRID ({len(loaded_imgs)} covers)]")
        print(f"  {grid_gate.status:4s} | {grid_gate.gate:30s} | {grid_gate.summary}")
        if args.grid_out:
            build_profile_grid_sheet(img_paths, loaded_imgs, spec, grid_gate, Path(args.grid_out))
            print(f"Saved profile grid audit sheet: {args.grid_out}")
    elif args.grid_out:
        print("\nNOTE: --grid-out requires >=2 cover images; skipped.", file=sys.stderr)

    if args.json_out:
        payload = {
            "platform": spec.key,
            "files": per_file_reports,
            "grid": grid_gate_dict,
        }
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved JSON report: {args.json_out}")

    return 1 if any_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
