from __future__ import annotations

import math
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "source"
PUBLIC_ART = ROOT / "public" / "art"
WORK_CUTOUTS = ROOT / "work" / "cutouts"


def extract_cutouts() -> dict[int, Image.Image]:
    from rembg import new_session, remove

    WORK_CUTOUTS.mkdir(parents=True, exist_ok=True)
    session = new_session("u2net")
    cutouts: dict[int, Image.Image] = {}

    for index in (2, 3, 4):
        image = Image.open(SOURCE / f"img-{index}.jpg").convert("RGB")
        if index == 3:
            draw = ImageDraw.Draw(image)
            width, height = image.size
            draw.rectangle([0, 0, width, int(height * 0.175)], fill=(235, 225, 205))
            draw.rectangle([0, int(height * 0.81), width, height], fill=(150, 130, 95))
        cut = remove(
            image,
            session=session,
            alpha_matting=True,
            alpha_matting_foreground_threshold=240,
            alpha_matting_background_threshold=20,
            alpha_matting_erode_size=6,
        )
        cut.save(WORK_CUTOUTS / f"cut-{index}.png")
        cutouts[index] = cut.convert("RGBA")

    cutouts[2] = crop_to_alpha(cutouts[2], 6)
    cutouts[3] = crop_to_alpha(cutouts[3], 6)
    cutouts[4] = crop_to_alpha(cutouts[4], 6)
    return cutouts


def crop_to_alpha(image: Image.Image, padding: int) -> Image.Image:
    alpha = np.array(image)[:, :, 3]
    ys, xs = np.where(alpha > 20)
    box = (
        max(int(xs.min()) - padding, 0),
        max(int(ys.min()) - padding, 0),
        min(int(xs.max()) + padding + 1, image.width),
        min(int(ys.max()) + padding + 1, image.height),
    )
    return image.crop(box)


def tone_map(image: Image.Image, edge_gain: float = 0.35, clahe_clip: float = 2.0, gamma: float = 0.85, masked: bool = True) -> np.ndarray:
    rgba = np.array(image).astype(np.float32) / 255.0
    rgb = rgba[:, :, :3]
    alpha = rgba[:, :, 3]
    gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    gray_u8 = (gray * 255).astype(np.uint8)
    clahe = cv2.createCLAHE(clipLimit=clahe_clip, tileGridSize=(6, 6)).apply(gray_u8).astype(np.float32) / 255.0
    blurred = cv2.GaussianBlur(gray, (0, 0), 1.2)
    grad_x = cv2.Sobel(blurred, cv2.CV_32F, 1, 0, ksize=3)
    grad_y = cv2.Sobel(blurred, cv2.CV_32F, 0, 1, ksize=3)
    edge = cv2.GaussianBlur(np.sqrt(grad_x * grad_x + grad_y * grad_y), (0, 0), 1.0)
    edge = np.clip(edge / (np.percentile(edge, 97) + 1e-6), 0, 1)
    base = 0.62 * clahe + 0.38 * gray
    tone = np.clip(base + edge_gain * edge * (0.35 + 0.65 * base), 0, 1)
    mask = alpha > 0.15
    if masked and mask.sum() > 0:
        low, high = np.percentile(tone[mask], [4, 98])
        tone = np.clip((tone - low) / (high - low + 1e-6), 0, 1)
    tone = tone**gamma
    if masked:
        tone = tone * alpha
    return tone.astype(np.float32)


def battle_alpha_mask(width: int, height: int) -> np.ndarray:
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    u = xx / width
    v = yy / height
    distance = np.sqrt(((u - 0.5) / 0.62) ** 2 + ((v - 0.48) / 0.62) ** 2)
    fade = np.clip((1.06 - distance) / 0.45, 0, 1)
    fade = fade * fade * (3 - 2 * fade)
    bottom = np.clip((0.985 - v) / 0.12, 0, 1)
    bottom = bottom * bottom * (3 - 2 * bottom)
    top = np.clip((v - 0.01) / 0.06, 0, 1)
    return (fade * bottom * top).astype(np.float32)


def render_dots(
    tone: np.ndarray,
    out_width: int,
    spacing: float = 6.0,
    max_radius: float = 2.3,
    supersample: int = 3,
    color: tuple[int, int, int] = (230, 228, 218),
    threshold: float = 0.10,
    alpha: float = 0.95,
    seed: int = 4,
    gamma: float = 0.86,
    tone_weight: float | None = None,
) -> Image.Image:
    height, width = tone.shape
    out_height = round(out_width * height / width)
    canvas_w = out_width * supersample
    canvas_h = out_height * supersample
    rgba = np.zeros((canvas_h, canvas_w, 4), dtype=np.float32)
    step = spacing * supersample
    rows = int(canvas_h / step) + 2
    cols = int(canvas_w / step) + 2
    offset_x = (canvas_w - (cols - 1) * step) / 2
    offset_y = (canvas_h - (rows - 1) * step) / 2
    rng = np.random.default_rng(seed)
    dot_color = (color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, alpha)

    for row in range(rows):
        for col in range(cols):
            x = offset_x + col * step
            y = offset_y + row * step
            sample_x = min(max(int(x / canvas_w * width), 0), width - 1)
            sample_y = min(max(int(y / canvas_h * height), 0), height - 1)
            value = float(tone[sample_y, sample_x])
            if tone_weight is not None:
                value *= float(tone_weight[sample_y, sample_x])
            value = value**gamma + (rng.random() - 0.5) * 0.05
            if value <= threshold:
                continue
            level = (value - threshold) / (1 - threshold)
            radius = max_radius * supersample * (level**0.72)
            if radius < 0.28 * supersample:
                continue
            radius *= 0.94 + 0.12 * rng.random()
            cv2.circle(
                rgba,
                (int(round(x * 16)), int(round(y * 16))),
                int(round(radius * 16)),
                dot_color,
                -1,
                lineType=cv2.LINE_AA,
                shift=4,
            )

    pixels = (np.clip(rgba, 0, 1) * 255).astype(np.uint8)
    return Image.fromarray(pixels, "RGBA").resize((out_width, out_height), Image.LANCZOS)


def smoothstep(edge0: float, edge1: float, values: np.ndarray) -> np.ndarray:
    t = np.clip((values - edge0) / (edge1 - edge0 + 1e-9), 0, 1)
    return t * t * (3 - 2 * t)


def stroke(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], widths, value: int = 255) -> None:
    for index in range(len(points) - 1):
        x0, y0 = points[index]
        x1, y1 = points[index + 1]
        w0 = widths[index] if isinstance(widths, (list, tuple)) else widths
        w1 = widths[index + 1] if isinstance(widths, (list, tuple)) else widths
        segments = 14
        for step in range(segments):
            t0 = step / segments
            t1 = (step + 1) / segments
            xa = x0 + (x1 - x0) * t0
            ya = y0 + (y1 - y0) * t0
            xb = x0 + (x1 - x0) * t1
            yb = y0 + (y1 - y0) * t1
            width_value = w0 + (w1 - w0) * (t0 + t1) / 2
            draw.line([(xa, ya), (xb, yb)], fill=value, width=max(1, int(round(width_value))))
            radius = width_value / 2
            draw.ellipse([xb - radius, yb - radius, xb + radius, yb + radius], fill=value)


def make_tree_tone(width: int = 800, height: int = 1040, circular: bool = False) -> np.ndarray:
    scale = 2
    w = width * scale
    h = height * scale
    img = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(img)

    def px(u: float) -> float:
        return u * w

    def py(v: float) -> float:
        return v * h

    def polyline(points, widths, value=255):
        stroke(
            draw,
            [(px(u), py(v)) for u, v in points],
            [item * w for item in (widths if isinstance(widths, list) else [widths] * len(points))],
            value,
        )

    halo = Image.new("L", (w, h), 0)
    halo_draw = ImageDraw.Draw(halo)
    halo_draw.ellipse([px(0.16), py(0.10), px(0.84), py(0.56)], fill=54)
    halo = halo.filter(ImageFilter.GaussianBlur(w * 0.07))
    img = Image.fromarray(np.maximum(np.array(img), np.array(halo)))
    draw = ImageDraw.Draw(img)

    cx, cy, radius = 0.5, 0.185, 0.082
    for ring_radius, ring_value, stroke_width in [(radius * 1.28, 70, 0.004), (radius, 215, 0.008)]:
        draw.ellipse(
            [px(cx - ring_radius), py(cy - ring_radius * w / h), px(cx + ring_radius), py(cy + ring_radius * w / h)],
            outline=ring_value,
            width=max(1, int(stroke_width * w)),
        )
    disc = Image.new("L", (w, h), 0)
    disc_draw = ImageDraw.Draw(disc)
    disc_draw.ellipse(
        [px(cx - radius * 0.93), py(cy - radius * 0.93 * w / h), px(cx + radius * 0.93), py(cy + radius * 0.93 * w / h)],
        fill=118,
    )
    disc = disc.filter(ImageFilter.GaussianBlur(w * 0.008))
    img = Image.fromarray(np.maximum(np.array(img), np.array(disc)))
    draw = ImageDraw.Draw(img)

    polyline([(0.50, 0.707), (0.455, 0.765), (0.405, 0.805), (0.345, 0.855), (0.29, 0.895), (0.225, 0.93)], [0.040, 0.033, 0.027, 0.022, 0.016, 0.008], 235)
    polyline([(0.50, 0.707), (0.548, 0.765), (0.60, 0.81), (0.658, 0.855), (0.72, 0.895), (0.785, 0.93)], [0.040, 0.033, 0.027, 0.022, 0.016, 0.008], 235)
    polyline([(0.50, 0.72), (0.495, 0.80), (0.488, 0.875), (0.505, 0.945), (0.53, 0.972)], [0.036, 0.026, 0.018, 0.011, 0.005], 225)
    polyline([(0.405, 0.805), (0.365, 0.825), (0.315, 0.835), (0.27, 0.833)], [0.018, 0.013, 0.009, 0.004], 205)
    polyline([(0.60, 0.81), (0.642, 0.83), (0.69, 0.842), (0.735, 0.835)], [0.018, 0.013, 0.009, 0.004], 205)
    polyline([(0.345, 0.855), (0.32, 0.895), (0.275, 0.94), (0.235, 0.962)], [0.015, 0.011, 0.007, 0.003], 190)
    polyline([(0.658, 0.855), (0.685, 0.90), (0.73, 0.94), (0.77, 0.958)], [0.015, 0.011, 0.007, 0.003], 190)
    polyline([(0.45, 0.79), (0.43, 0.86), (0.40, 0.91)], [0.016, 0.011, 0.006], 180)
    polyline([(0.553, 0.79), (0.575, 0.86), (0.60, 0.91)], [0.016, 0.011, 0.006], 180)

    polyline([(0.50, 0.735), (0.497, 0.68), (0.492, 0.62), (0.494, 0.56), (0.50, 0.50), (0.506, 0.445)], [0.056, 0.050, 0.044, 0.040, 0.036, 0.030], 250)
    polyline([(0.477, 0.70), (0.472, 0.62), (0.476, 0.54), (0.486, 0.47)], [0.004, 0.004, 0.0035, 0.0025], 255)
    polyline([(0.523, 0.69), (0.525, 0.62), (0.521, 0.55), (0.515, 0.49)], [0.004, 0.004, 0.0035, 0.0025], 255)

    polyline([(0.50, 0.52), (0.452, 0.475), (0.40, 0.44), (0.345, 0.38), (0.305, 0.335), (0.255, 0.285), (0.22, 0.255)], [0.032, 0.028, 0.024, 0.021, 0.018, 0.013, 0.007], 245)
    polyline([(0.40, 0.44), (0.37, 0.39), (0.355, 0.335), (0.36, 0.285), (0.37, 0.255)], [0.020, 0.016, 0.013, 0.009, 0.005], 230)
    polyline([(0.345, 0.38), (0.31, 0.375), (0.27, 0.365), (0.235, 0.34)], [0.015, 0.012, 0.009, 0.005], 215)
    polyline([(0.305, 0.335), (0.315, 0.295), (0.30, 0.255)], [0.013, 0.009, 0.005], 220)
    polyline([(0.50, 0.52), (0.548, 0.475), (0.60, 0.44), (0.655, 0.38), (0.695, 0.335), (0.745, 0.285), (0.78, 0.255)], [0.032, 0.028, 0.024, 0.021, 0.018, 0.013, 0.007], 245)
    polyline([(0.60, 0.44), (0.63, 0.39), (0.645, 0.335), (0.64, 0.285), (0.63, 0.255)], [0.020, 0.016, 0.013, 0.009, 0.005], 230)
    polyline([(0.655, 0.38), (0.69, 0.375), (0.73, 0.365), (0.765, 0.34)], [0.015, 0.012, 0.009, 0.005], 215)
    polyline([(0.695, 0.335), (0.685, 0.295), (0.70, 0.255)], [0.013, 0.009, 0.005], 220)
    polyline([(0.50, 0.445), (0.497, 0.385), (0.488, 0.33), (0.47, 0.285), (0.455, 0.245), (0.462, 0.21)], [0.026, 0.022, 0.018, 0.014, 0.010, 0.005], 240)
    polyline([(0.505, 0.44), (0.516, 0.385), (0.535, 0.33), (0.552, 0.29), (0.56, 0.25), (0.548, 0.215)], [0.024, 0.020, 0.016, 0.012, 0.008, 0.004], 230)
    polyline([(0.488, 0.33), (0.515, 0.30), (0.535, 0.27)], [0.013, 0.009, 0.005], 225)
    polyline([(0.47, 0.285), (0.445, 0.27), (0.42, 0.27)], [0.011, 0.008, 0.004], 210)
    polyline([(0.552, 0.29), (0.58, 0.28), (0.60, 0.26)], [0.011, 0.008, 0.004], 210)

    rng = np.random.default_rng(11)
    clusters = [
        (0.23, 0.25, 0.060, 0.050, 95), (0.30, 0.24, 0.070, 0.055, 110), (0.37, 0.23, 0.065, 0.050, 115),
        (0.44, 0.19, 0.060, 0.040, 115), (0.55, 0.19, 0.060, 0.040, 115), (0.63, 0.23, 0.065, 0.050, 115),
        (0.70, 0.24, 0.070, 0.055, 110), (0.78, 0.255, 0.055, 0.05, 95), (0.28, 0.33, 0.050, 0.045, 95),
        (0.36, 0.31, 0.050, 0.04, 105), (0.64, 0.31, 0.050, 0.04, 105), (0.72, 0.33, 0.050, 0.045, 95),
        (0.50, 0.28, 0.08, 0.05, 90), (0.19, 0.30, 0.035, 0.035, 70), (0.81, 0.30, 0.035, 0.035, 70),
    ]
    leaf = Image.new("L", (w, h), 0)
    leaf_draw = ImageDraw.Draw(leaf)
    for cluster_x, cluster_y, spread_x, spread_y, amount in clusters:
        xs = rng.normal(cluster_x, spread_x, amount)
        ys = rng.normal(cluster_y, spread_y, amount)
        for x, y in zip(xs, ys):
            radius_px = rng.uniform(0.004, 0.011) * w
            leaf_draw.ellipse(
                [x * w - radius_px, y * h - radius_px * 0.85, x * w + radius_px, y * h + radius_px * 0.85],
                fill=int(rng.uniform(150, 255)),
            )
    for _ in range(110):
        chosen = clusters[rng.integers(len(clusters))]
        x = rng.normal(chosen[0], chosen[2] * 1.8)
        y = rng.normal(chosen[1], chosen[3] * 1.8)
        if not (0.12 < x < 0.88 and 0.10 < y < 0.40):
            continue
        radius_px = rng.uniform(0.002, 0.005) * w
        leaf_draw.ellipse([x * w - radius_px, y * h - radius_px, x * w + radius_px, y * h + radius_px], fill=int(rng.uniform(120, 230)))
    leaf = leaf.filter(ImageFilter.GaussianBlur(w * 0.0035))
    img = Image.fromarray(np.maximum(np.array(img), np.array(leaf)))
    draw = ImageDraw.Draw(img)

    land = Image.new("L", (w, h), 0)
    land_draw = ImageDraw.Draw(land)
    land_draw.ellipse([px(0.12), py(0.69), px(0.52), py(0.78)], fill=80)
    land_draw.ellipse([px(0.48), py(0.69), px(0.88), py(0.78)], fill=80)
    land = land.filter(ImageFilter.GaussianBlur(w * 0.02))
    img = Image.fromarray(np.maximum(np.array(img), np.array(land)))
    draw = ImageDraw.Draw(img)
    polyline([(0.17, 0.718), (0.28, 0.706), (0.40, 0.712), (0.47, 0.72)], [0.004, 0.005, 0.004, 0.003], 190)
    polyline([(0.53, 0.72), (0.60, 0.712), (0.72, 0.706), (0.83, 0.718)], [0.003, 0.004, 0.005, 0.004], 190)

    for _ in range(46):
        x = rng.uniform(0.12, 0.88)
        y = rng.uniform(0.07, 0.36)
        if (x - 0.5) ** 2 / 0.42**2 + (y - 0.25) ** 2 / 0.2**2 > 1:
            continue
        radius_px = rng.uniform(0.0016, 0.0042) * w
        draw.ellipse([x * w - radius_px, y * h - radius_px, x * w + radius_px, y * h + radius_px], fill=int(rng.uniform(130, 230)))

    polyline([(0.18, 0.92), (0.24, 0.875), (0.30, 0.90), (0.34, 0.945)], [0.004, 0.006, 0.005, 0.003], 160)
    polyline([(0.82, 0.92), (0.76, 0.875), (0.70, 0.90), (0.66, 0.945)], [0.004, 0.006, 0.005, 0.003], 160)
    for _ in range(36):
        x = rng.uniform(0.15, 0.85)
        y = rng.uniform(0.80, 0.975)
        if 0.38 < x < 0.62 and y < 0.9:
            continue
        radius_px = rng.uniform(0.0016, 0.004) * w
        draw.ellipse([x * w - radius_px, y * h - radius_px, x * w + radius_px, y * h + radius_px], fill=int(rng.uniform(110, 210)))

    tone = np.array(img).astype(np.float32) / 255.0
    tone = cv2.GaussianBlur(tone, (0, 0), 1.2)
    tone = np.clip(tone * 1.18, 0, 1)

    if circular:
        center_x, center_y, outer = 0.5, 0.5, 0.465
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        u = xx / w
        v = yy / h
        radial = np.sqrt((u - center_x) ** 2 + ((v - center_y) * h / w) ** 2)
        inside = (radial <= outer).astype(np.float32)
        ring = np.zeros_like(tone)
        ring += ((radial < outer) & (radial > outer - 0.012)).astype(np.float32)
        ring += 0.55 * ((radial < outer - 0.022) & (radial > outer - 0.026)).astype(np.float32)
        angle = np.arctan2((v - center_y) * h / w, u - center_x)
        degrees = (np.degrees(angle) + 360) % 360
        ticks = (np.abs(((degrees + 7.5) % 15) - 7.5) < 1.5) & (radial > outer - 0.06) & (radial < outer - 0.03)
        ring += ticks.astype(np.float32) * 0.8
        for marker in (90, 180, 270, 0):
            radians = math.radians(marker)
            marker_x = center_x + math.cos(radians) * (outer - 0.075)
            marker_y = center_y + math.sin(radians) * (outer - 0.075) * w / h
            marker_radius = outer * 0.022
            orb = ((u - marker_x) ** 2 + ((v - marker_y) * h / w) ** 2) < marker_radius * marker_radius
            ring = np.maximum(ring, orb.astype(np.float32))
        tone = tone * inside + np.clip(ring, 0, 1) * inside
        tone *= np.clip((outer - radial) / 0.006, 0, 1)
        tone = cv2.GaussianBlur(tone, (0, 0), 1.0)
    return tone


def world_weight(tone: np.ndarray, world: str) -> np.ndarray:
    height, width = tone.shape
    yy = np.linspace(0, 1, height)[:, None]
    upper = 1 - smoothstep(0.32, 0.40, yy)
    lower = smoothstep(0.64, 0.72, yy)
    middle = 1 - upper - lower
    weight = {"upper": upper, "middle": middle, "lower": lower}[world]
    return np.broadcast_to(0.34 + 0.66 * weight, (height, width)).astype(np.float32)


def save_webp(image: Image.Image, name: str) -> None:
    path = PUBLIC_ART / name
    image.save(path, "WEBP", quality=94, method=6)
    print(f"{name}: {image.width}x{image.height}, {path.stat().st_size // 1024} KB")


def main() -> None:
    PUBLIC_ART.mkdir(parents=True, exist_ok=True)
    cutouts = extract_cutouts()

    dot_options = dict(color=(232, 230, 220), alpha=0.95, threshold=0.10)
    save_webp(render_dots(tone_map(cutouts[2]), 880, spacing=6.05, max_radius=2.3, seed=4, **dot_options), "dot-nyurgun.webp")
    save_webp(render_dots(tone_map(cutouts[3]), 820, spacing=5.9, max_radius=2.25, seed=7, **dot_options), "dot-aar-toyon.webp")
    save_webp(render_dots(tone_map(cutouts[4]), 820, spacing=6.0, max_radius=2.3, seed=9, **dot_options), "dot-er-sogotokh.webp")

    battle = Image.open(SOURCE / "img-5.jpg").convert("RGBA")
    battle_tone = tone_map(battle, gamma=0.9, masked=False)
    battle_mask = battle_alpha_mask(battle.width, battle.height)
    save_webp(render_dots(battle_tone, 960, spacing=6.2, max_radius=2.35, seed=12, tone_weight=battle_mask, **dot_options), "dot-battle.webp")

    sigil_tone = make_tree_tone(760, 760, circular=True)
    tree_tone = make_tree_tone(800, 1040, circular=False)
    for world in ("upper", "middle", "lower"):
        sigil_dots = render_dots(sigil_tone, 900, spacing=5.85, max_radius=2.25, seed=3, gamma=0.86, tone_weight=world_weight(sigil_tone, world), **dot_options)
        save_webp(sigil_dots, f"dot-sigil-{world}.webp")
    for world in ("upper", "middle", "lower"):
        tree_dots = render_dots(tree_tone, 840, spacing=5.85, max_radius=2.25, seed=5, gamma=0.86, tone_weight=world_weight(tree_tone, world), **dot_options)
        save_webp(tree_dots, f"dot-tree-{world}.webp")


if __name__ == "__main__":
    main()
