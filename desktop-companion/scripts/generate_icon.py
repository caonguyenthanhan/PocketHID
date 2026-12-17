"""Generate the custom multi-resolution PocketHID brand icon (``assets/pockethid.ico``).

Design:
- Crisp rounded dark-slate badge (``#0F172A`` -> ``#1E293B`` subtle depth)
- Glowing cyan-to-blue gradient ring (``#06B6D4`` -> ``#3B82F6``)
- Bold studio white microphone silhouette centered cleanly
- Subtle wireless voice-wave arcs flanking the microphone capsule
- Exported at 16, 24, 32, 48, 64, 128, and 256 px inside a single ``.ico`` file
  using BMP DIB frames for maximum Windows / Tkinter / PyInstaller / Inno Setup
  compatibility.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image, ImageDraw, ImageFilter

ICON_SIZES: tuple[tuple[int, int], ...] = (
    (16, 16),
    (24, 24),
    (32, 32),
    (48, 48),
    (64, 64),
    (128, 128),
    (256, 256),
)

DEFAULT_OUTPUT_PATH: Path = (
    Path(__file__).resolve().parents[1] / "assets" / "pockethid.ico"
)


def _lerp_color(
    c1: tuple[int, int, int],
    c2: tuple[int, int, int],
    t: float,
) -> tuple[int, int, int]:
    clamped = max(0.0, min(1.0, t))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * clamped)),
        int(round(c1[1] + (c2[1] - c1[1]) * clamped)),
        int(round(c1[2] + (c2[2] - c1[2]) * clamped)),
    )


def _build_diagonal_gradient(
    size: int,
    top_left: tuple[int, int, int],
    bottom_right: tuple[int, int, int],
) -> Image.Image:
    """Create a smooth diagonal RGB gradient image (size x size)."""
    grad = Image.new("RGBA", (size, size))
    pixels = grad.load()
    denom = float(max(1, 2 * (size - 1)))
    for y in range(size):
        for x in range(size):
            t = (x + y) / denom
            r, g, b = _lerp_color(top_left, bottom_right, t)
            pixels[x, y] = (r, g, b, 255)
    return grad


def render_brand_icon_master(canvas_size: int = 512) -> Image.Image:
    """Render the PocketHID Desktop brand icon at high resolution (RGBA)."""
    s = canvas_size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # 1. Rounded dark-slate badge base (#0F172A -> #16233A)
    margin = int(round(s * 0.055))
    radius = int(round(s * 0.22))
    badge_box = (margin, margin, s - margin, s - margin)

    badge_mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(badge_mask).rounded_rectangle(badge_box, radius=radius, fill=255)

    badge_bg = _build_diagonal_gradient(s, (15, 23, 42), (24, 38, 66))
    img = Image.composite(badge_bg, img, badge_mask)

    # 2. Subtle radial cyan ambient glow behind microphone inside the badge
    glow_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow_layer)
    cx = s // 2
    cy = int(round(s * 0.47))
    glow_r = int(round(s * 0.30))
    glow_draw.ellipse(
        (cx - glow_r, cy - glow_r, cx + glow_r, cy + glow_r),
        fill=(6, 182, 212, 68),
    )
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=s * 0.085))
    glow_clipped = Image.composite(glow_layer, Image.new("RGBA", (s, s), (0, 0, 0, 0)), badge_mask)
    img = Image.alpha_composite(img, glow_clipped)

    # 3. Glowing cyan-to-blue gradient ring around the rounded badge (#06B6D4 -> #3B82F6)
    ring_inset = int(round(s * 0.095))
    ring_width = max(4, int(round(s * 0.048)))
    ring_radius = int(round(s * 0.19))
    ring_box = (ring_inset, ring_inset, s - ring_inset, s - ring_inset)

    ring_mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(ring_mask).rounded_rectangle(
        ring_box,
        radius=ring_radius,
        outline=255,
        width=ring_width,
    )

    ring_grad = _build_diagonal_gradient(s, (6, 182, 212), (59, 130, 246))

    # Soft outer/inner bloom around the ring
    ring_glow = Image.composite(
        ring_grad, Image.new("RGBA", (s, s), (0, 0, 0, 0)), ring_mask
    )
    ring_glow_blur = ring_glow.filter(ImageFilter.GaussianBlur(radius=s * 0.026))
    ring_glow_clipped = Image.composite(
        ring_glow_blur, Image.new("RGBA", (s, s), (0, 0, 0, 0)), badge_mask
    )
    img = Image.alpha_composite(img, ring_glow_clipped)
    img = Image.alpha_composite(img, ring_glow)

    # 4. Subtle cyan wireless wave arcs flanking the microphone capsule
    wave_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    wave_draw = ImageDraw.Draw(wave_layer)
    wave_cy = int(round(s * 0.405))
    wave_stroke = max(3, int(round(s * 0.032)))

    # Inner & outer symmetric wave arcs (left and right of capsule)
    for r_frac, alpha, color in (
        (0.205, 225, (103, 232, 249)),  # bright cyan inner wave
        (0.285, 165, (56, 189, 248)),   # sky-blue outer wave
    ):
        r = int(round(s * r_frac))
        arc_box = (cx - r, wave_cy - r, cx + r, wave_cy + r)
        # Right wave arc (-38 deg .. +38 deg)
        wave_draw.arc(
            arc_box,
            start=-38,
            end=38,
            fill=(*color, alpha),
            width=wave_stroke,
        )
        # Left wave arc (142 deg .. 218 deg)
        wave_draw.arc(
            arc_box,
            start=142,
            end=218,
            fill=(*color, alpha),
            width=wave_stroke,
        )
        # Round end-caps on the arcs for crisp vector aesthetics
        cap_r = wave_stroke / 2.0
        for deg in (-38, 38, 142, 218):
            rad = math.radians(deg)
            ex = cx + (r - wave_stroke / 2.0) * math.cos(rad)
            ey = wave_cy + (r - wave_stroke / 2.0) * math.sin(rad)
            wave_draw.ellipse(
                (ex - cap_r, ey - cap_r, ex + cap_r, ey + cap_r),
                fill=(*color, alpha),
            )
    img = Image.alpha_composite(img, wave_layer)

    # 5. Bold studio white microphone silhouette (centered, crisp at 16px..256px)
    mic_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    mic_draw = ImageDraw.Draw(mic_layer)
    white = (255, 255, 255, 255)

    # Microphone capsule
    cap_w = int(round(s * 0.195))
    cap_top = int(round(s * 0.225))
    cap_bottom = int(round(s * 0.545))
    mic_draw.rounded_rectangle(
        (cx - cap_w // 2, cap_top, cx + cap_w // 2, cap_bottom),
        radius=cap_w // 2,
        fill=white,
    )

    # Subtle studio grille lines carved into capsule (visible at >= 32px)
    grille_color = (15, 23, 42, 70)
    grille_h = max(2, int(round(s * 0.014)))
    grille_half_w = int(round(cap_w * 0.26))
    for frac in (0.315, 0.365, 0.415):
        gy = int(round(s * frac))
        mic_draw.rounded_rectangle(
            (cx - grille_half_w, gy, cx + grille_half_w, gy + grille_h),
            radius=grille_h // 2,
            fill=grille_color,
        )

    # U-cradle arc around capsule
    stroke = max(4, int(round(s * 0.046)))
    cradle_r = int(round(s * 0.175))
    cradle_cy = int(round(s * 0.455))
    cradle_box = (
        cx - cradle_r,
        cradle_cy - cradle_r,
        cx + cradle_r,
        cradle_cy + cradle_r,
    )
    mic_draw.arc(
        cradle_box,
        start=0,
        end=180,
        fill=white,
        width=stroke,
    )
    # Rounded end-caps on top of the U-cradle
    end_r = stroke / 2.0
    for sx in (cx - cradle_r + end_r, cx + cradle_r - end_r):
        mic_draw.ellipse(
            (sx - end_r, cradle_cy - end_r, sx + end_r, cradle_cy + end_r),
            fill=white,
        )

    # Stand vertical stem
    stem_top = cradle_cy + cradle_r - stroke // 2
    stem_bottom = int(round(s * 0.745))
    mic_draw.rounded_rectangle(
        (cx - stroke // 2, stem_top, cx + stroke // 2, stem_bottom),
        radius=stroke // 4,
        fill=white,
    )

    # Sturdy rounded base
    base_half = int(round(s * 0.145))
    base_h = max(4, int(round(s * 0.048)))
    mic_draw.rounded_rectangle(
        (cx - base_half, stem_bottom - base_h // 2, cx + base_half, stem_bottom + base_h // 2),
        radius=base_h // 2,
        fill=white,
    )

    # Subtle drop shadow behind microphone for extra contrast
    mic_shadow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    shadow_alpha = mic_layer.getchannel("A")
    shadow_tint = Image.new("RGBA", (s, s), (2, 6, 23, 120))
    mic_shadow = Image.composite(shadow_tint, mic_shadow, shadow_alpha)
    mic_shadow = mic_shadow.filter(ImageFilter.GaussianBlur(radius=s * 0.015))
    img = Image.alpha_composite(img, mic_shadow)
    img = Image.alpha_composite(img, mic_layer)

    return img


def generate_icon(
    output_path: Path = DEFAULT_OUTPUT_PATH,
    *,
    sizes: Sequence[tuple[int, int]] = ICON_SIZES,
) -> Path:
    """Render and write the multi-resolution Windows ``.ico`` file."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    master = render_brand_icon_master(canvas_size=512)
    ordered_sizes = sorted(sizes, key=lambda pair: pair[0], reverse=True)
    frames = [
        master.resize(sz, Image.Resampling.LANCZOS) for sz in ordered_sizes
    ]

    # Use classic BMP DIB frames for universal Win32 / Tkinter / Inno Setup compatibility
    frames[0].save(
        target,
        format="ICO",
        sizes=ordered_sizes,
        append_images=frames[1:],
        bitmap_format="bmp",
    )
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate PocketHID Desktop multi-resolution Windows .ico asset."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help=f"Output .ico path (default: {DEFAULT_OUTPUT_PATH})",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    out = generate_icon(args.output)
    print(f"Generated PocketHID icon: {out} ({out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
