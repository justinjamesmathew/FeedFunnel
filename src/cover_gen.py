"""Cover image generation for blog posts.

Pipeline: Gemini AI (via Google AI Studio) → OpenRouter AI → SVG fallback.
Gemini uses gemini-2.5-flash-image with image modality and auto-pads
square outputs to 1200×630 LinkedIn landscape format.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import os
import random
import textwrap
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger("cover_gen")

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "covers"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ── Brand Config ──────────────────────────────────────────────────────

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
BRAND_FILE = CONFIG_DIR / "brand.yaml"

_BRAND_CACHE: dict[str, Any] | None = None


class BrandConfig:
    """Loaded brand guidance covering colours, typography, and design rules.

    Both SVG layout functions and Gemini prompt builders read from this
    so that every cover follows the same visual identity regardless of
    the rendering backend.
    """

    def __init__(self, data: dict[str, Any]) -> None:
        b = data.get("brand", data)
        self.name: str = b.get("name", "FeedFunnel")
        self.tagline: str = b.get("tagline", "")
        colors_raw = b.get("colors", {})
        self.colors: dict[str, str] = {
            "primary": colors_raw.get("primary", "#38bdf8"),
            "secondary": colors_raw.get("secondary", "#0f172a"),
            "surface": colors_raw.get("surface", "#1e293b"),
            "text": colors_raw.get("text", "#f1f5f9"),
            "muted": colors_raw.get("muted", "#94a3b8"),
        }
        self.accent_gradient: tuple[str, str] = (
            colors_raw.get("accent_gradient", {}).get("start", self.colors["primary"]),
            colors_raw.get("accent_gradient", {}).get("end", "#818cf8"),
        )

        ty = b.get("typography", {})
        self.heading_font: dict[str, Any] = ty.get("heading", {})
        self.subtitle_font: dict[str, Any] = ty.get("subtitle", {})
        self.body_font: dict[str, Any] = ty.get("body", {})
        self.meta_font: dict[str, Any] = ty.get("meta", {})

        logo_raw = b.get("logo", {})
        self.logo_text: str = logo_raw.get("text", self.name)
        self.logo_placement: str = logo_raw.get("placement", "bottom-left")
        self.logo_opacity: float = float(logo_raw.get("opacity", 0.4))

        dl = b.get("design_language", {})
        self.style: str = dl.get("style", "minimal-editorial")
        self.style_description: str = dl.get("description", "")
        self.rules: list[str] = dl.get("rules", [])
        self.prohibited: list[str] = dl.get("prohibited_subjects", [])
        self.signature_element: str = dl.get("signature_element", "")

        self.templates: dict[str, dict[str, str]] = b.get("templates", {})
        self._palettes: dict[str, dict[str, str]] = {
            "dark": {"bg1": "#0f172a", "bg2": "#1e293b", "accent": self.colors["primary"],
                     "text": self.colors["text"], "muted": self.colors["muted"]},
            "warm": {"bg1": "#1c1917", "bg2": "#292524", "accent": "#f97316",
                     "text": "#fafaf9", "muted": "#a8a29e"},
            "ocean": {"bg1": "#082f49", "bg2": "#0c4a6e", "accent": "#22d3ee",
                      "text": "#f0f9ff", "muted": "#7dd3fc"},
            "midnight": {"bg1": "#020617", "bg2": "#0f172a", "accent": "#a78bfa",
                         "text": "#f8fafc", "muted": "#94a3b8"},
            "forest": {"bg1": "#052e16", "bg2": "#14532d", "accent": "#4ade80",
                       "text": "#f0fdf4", "muted": "#86efac"},
        }

    @classmethod
    def load(cls, path: str | Path | None = None) -> BrandConfig:
        """Load brand config from YAML, caching the result.

        Returns a fully-populated BrandConfig.  If the file is missing
        or YAML is unavailable, returns the hardcoded defaults so
        everything still works without a brand.yaml.
        """
        global _BRAND_CACHE
        if _BRAND_CACHE is not None:
            return cls(_BRAND_CACHE)

        path = path or BRAND_FILE
        try:
            import yaml
            raw = yaml.safe_load(Path(path).read_text()) or {}
            _BRAND_CACHE = raw
        except Exception:
            _BRAND_CACHE = {}
        return cls(_BRAND_CACHE)

    def palette(self, name: str = "dark") -> dict[str, str]:
        """Resolve a palette name to colour dict.  Falls back to brand
        primary colours if the palette isn't in the built-in set."""
        p = self._palettes.get(name)
        if p:
            return p
        return {
            "bg1": self.colors["secondary"],
            "bg2": self.colors["surface"],
            "accent": self.colors["primary"],
            "text": self.colors["text"],
            "muted": self.colors["muted"],
        }

    def template_for(self, article_type: str | None) -> dict[str, str]:
        """Return (layout, palette) for an article type, or the default."""
        tpl = self.templates.get(article_type or "", {})
        if not tpl:
            tpl = self.templates.get("default", {"layout": "minimal", "palette": "dark"})
        return tpl

    def gemini_prompt_block(self) -> str:
        """Build the brand instructions block injected into Gemini prompts."""
        lines = [f"Style: {self.style_description}"]
        if self.colors["primary"]:
            lines.append(f"Use {self.colors['primary']} as the primary accent colour.")
        for rule in self.rules:
            lines.append(f"- {rule}")
        if self.prohibited:
            lines.append(f"Avoid: {', '.join(self.prohibited[:6])}.")
        if self.signature_element:
            lines.append(f"Include: {self.signature_element}.")
        return "\n".join(lines)

    def svg_palette(self) -> dict[str, str]:
        """Build a palette dict from brand colours for SVG rendering."""
        return self.palette("brand")


# ── Palettes (legacy, kept for backward compat) ───────────────────────

PALETTES = {
    "dark": {"bg1": "#0f172a", "bg2": "#1e293b", "accent": "#38bdf8", "text": "#f1f5f9", "muted": "#94a3b8"},
    "warm": {"bg1": "#1c1917", "bg2": "#292524", "accent": "#f97316", "text": "#fafaf9", "muted": "#a8a29e"},
    "ocean": {"bg1": "#082f49", "bg2": "#0c4a6e", "accent": "#22d3ee", "text": "#f0f9ff", "muted": "#7dd3fc"},
    "midnight": {"bg1": "#020617", "bg2": "#0f172a", "accent": "#a78bfa", "text": "#f8fafc", "muted": "#94a3b8"},
    "forest": {"bg1": "#052e16", "bg2": "#14532d", "accent": "#4ade80", "text": "#f0fdf4", "muted": "#86efac"},
}


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _wrap_title(title: str, max_chars: int = 45) -> list[str]:
    """Wrap a title into 1-2 lines at word boundaries."""
    if len(title) <= max_chars:
        return [title]
    # Try to find a natural break (colon, em-dash, question mark)
    for split_char in [": ", " — ", " – ", "? ", "! "]:
        idx = title.find(split_char)
        if idx != -1 and idx < max_chars:
            rest = title[idx + len(split_char):]
            return [title[:idx] + split_char.rstrip(), rest]
    # Fall back to word wrapping
    wrapper = textwrap.TextWrapper(width=max_chars, break_long_words=False)
    lines = wrapper.wrap(title)
    return lines[:2]  # max 2 lines


def _svg_rect(x: int | float, y: int | float, w: int | float, h: int | float, fill: str, rx: int = 0, opacity: float = 1.0) -> str:
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" rx="{rx}" opacity="{opacity}"/>'


def _svg_circle(cx: int | float, cy: int | float, r: int | float, fill: str, opacity: float = 1.0) -> str:
    return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" opacity="{opacity}"/>'


# ── Layout: Geometric ────────────────────────────────────────────────

def _cover_geometric(p: dict, title_lines: list[str], subtitle: str, w: int, h: int) -> str:
    """Overlapping circles and blobs with depth."""
    elems = [
        # Background gradient
        '<rect width="100%" height="100%" fill="url(#bg)"/>',
        # Top accent bar
        _svg_rect(0, 0, w, 6, p["accent"]),
        # Bottom accent
        _svg_rect(0, h - 4, w * 3 // 4, 4, p["accent"], opacity=0.3),
        # Large background blob top-right
        _svg_circle(w - 80, 80, w // 5, p["accent"], 0.04),
        _svg_circle(w - 50, 50, w // 6, p["accent"], 0.06),
        # Background blob bottom-left
        _svg_circle(-60, h - 60, w // 4, p["bg2"], 0.5),
        # Mid-ground overlapping circles
        _svg_circle(w // 5, h // 2, 180, p["accent"], 0.06),
        _svg_circle(w // 3, h // 2 + 60, 140, p["accent"], 0.04),
        # Accent line decoration
        f'<line x1="80" y1="180" x2="200" y2="180" stroke="{p["accent"]}" stroke-width="3" opacity="0.5"/>',
    ]
    return _svg_base(p, title_lines, subtitle, w, h, elems)


# ── Layout: Network / Nodes ──────────────────────────────────────────

def _cover_network(p: dict, title_lines: list[str], subtitle: str, w: int, h: int) -> str:
    """Nodes and edges — for AI/tools topics."""
    nodes = [
        (w - 180, 120), (w - 60, 220), (w - 200, 260),
        (w - 300, 180), (w - 100, 380), (w - 320, 340),
        (100, h - 100), (200, h - 50), (300, h - 120),
    ]
    edges = [(0, 1), (1, 2), (2, 3), (0, 3), (1, 4), (2, 5), (4, 5), (0, 6), (6, 7), (7, 8), (6, 8)]
    elems = [
        '<rect width="100%" height="100%" fill="url(#bg)"/>',
        _svg_rect(0, 0, w, 6, p["accent"]),
        _svg_rect(0, h - 4, w * 3 // 4, 4, p["accent"], opacity=0.3),
    ]
    # Edges
    for a, b in edges:
        if a < len(nodes) and b < len(nodes):
            x1, y1 = nodes[a]
            x2, y2 = nodes[b]
            elems.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                         f'stroke="{p["accent"]}" stroke-width="1.5" opacity="0.15"/>')
    # Nodes
    for cx, cy in nodes:
        elems.append(_svg_circle(cx, cy, 6, p["accent"], 0.3))
        elems.append(_svg_circle(cx, cy, 3, p["text"], 0.5))
    # Accent line
    elems.append(f'<line x1="80" y1="180" x2="200" y2="180" stroke="{p["accent"]}" stroke-width="3" opacity="0.5"/>')
    return _svg_base(p, title_lines, subtitle, w, h, elems)


# ── Layout: Wave ─────────────────────────────────────────────────────

def _cover_wave(p: dict, title_lines: list[str], subtitle: str, w: int, h: int) -> str:
    """Sine wave patterns across the bottom and upper corner."""
    waves = []
    for i, (amp, freq, phase, op) in enumerate([
        (60, 0.008, 0, 0.04),
        (40, 0.012, 1.2, 0.06),
        (25, 0.015, 2.5, 0.08),
    ]):
        pts = []
        for x in range(0, w + 10, 10):
            y = h - 80 + amp * math.sin(freq * x + phase)
            pts.append(f"{x},{y}")
        waves.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{p["accent"]}" '
                     f'stroke-width="2" opacity="{op}"/>')

    elems = [
        '<rect width="100%" height="100%" fill="url(#bg)"/>',
        _svg_rect(0, 0, w, 6, p["accent"]),
    ]
    # Upper corner wave
    pts2 = []
    for x in range(0, w // 2 + 10, 10):
        y = 120 + 40 * math.sin(0.02 * x + 1.5)
        pts2.append(f"{x},{y}")
    waves.append(f'<polyline points="{" ".join(pts2)}" fill="none" stroke="{p["accent"]}" '
                 f'stroke-width="1.5" opacity="0.08"/>')
    elems.extend(waves)
    elems.append(_svg_rect(0, h - 4, w * 3 // 4, 4, p["accent"], opacity=0.3))
    return _svg_base(p, title_lines, subtitle, w, h, elems)


# ── Layout: Data Bars ───────────────────────────────────────────────

def _cover_data_bars(p: dict, title_lines: list[str], subtitle: str, w: int, h: int) -> str:
    """Abstract vertical bars like a chart — for data-driven topics."""
    bar_w = 18
    gap = 8
    bars_area_x = w - 350
    bar_area_h = 250
    bar_area_y = h - 80 - bar_area_h
    bar_hs = [180, 220, 120, 250, 150, 200, 90, 210, 160, 230, 140, 190]
    n = len(bar_hs)
    total_w = n * bar_w + (n - 1) * gap
    start_x = bars_area_x + (350 - total_w) // 2

    elems = [
        '<rect width="100%" height="100%" fill="url(#bg)"/>',
        _svg_rect(0, 0, w, 6, p["accent"]),
        _svg_rect(0, h - 4, w * 3 // 4, 4, p["accent"], opacity=0.3),
        # Baseline
        f'<line x1="{start_x}" y1="{bar_area_y + bar_area_h}" x2="{start_x + total_w}" y2="{bar_area_y + bar_area_h}" '
        f'stroke="{p["accent"]}" stroke-width="1" opacity="0.15"/>',
    ]
    for i, bh in enumerate(bar_hs):
        x = start_x + i * (bar_w + gap)
        y = bar_area_y + bar_area_h - bh
        opacity = 0.08 + 0.12 * (bh / max(bar_hs))
        elems.append(_svg_rect(x, y, bar_w, bh, p["accent"], rx=3, opacity=opacity))

    # Accent line
    elems.append(f'<line x1="80" y1="180" x2="200" y2="180" stroke="{p["accent"]}" stroke-width="3" opacity="0.5"/>')
    return _svg_base(p, title_lines, subtitle, w, h, elems)


# ── Layout: Minimal ──────────────────────────────────────────────────

def _cover_minimal(p: dict, title_lines: list[str], subtitle: str, w: int, h: int) -> str:
    """Clean editorial — single bold accent element."""
    elems = [
        '<rect width="100%" height="100%" fill="url(#bg)"/>',
        _svg_rect(0, 0, w, 6, p["accent"]),
        _svg_rect(0, h - 4, w * 3 // 4, 4, p["accent"], opacity=0.3),
        # Large subtle accent square in the background
        _svg_rect(w - 280, -20, 300, 300, p["accent"], rx=20, opacity=0.03),
        # Single accent diamond
        f'<polygon points="{w - 120,50} {w - 70,100} {w - 120,150} {w - 170,100}" '
        f'fill="none" stroke="{p["accent"]}" stroke-width="2" opacity="0.15"/>',
        # Small accent dot
        _svg_circle(w - 120, 100, 4, p["accent"], 0.3),
        # Accent line
        f'<line x1="80" y1="180" x2="200" y2="180" stroke="{p["accent"]}" stroke-width="3" opacity="0.5"/>',
    ]
    return _svg_base(p, title_lines, subtitle, w, h, elems)


# ── Layout: Rings ────────────────────────────────────────────────────

def _cover_rings(p: dict, title_lines: list[str], subtitle: str, w: int, h: int) -> str:
    """Concentric rings and arcs — depth and motion."""
    cx, cy = w - 160, h // 2
    elems = [
        '<rect width="100%" height="100%" fill="url(#bg)"/>',
        _svg_rect(0, 0, w, 6, p["accent"]),
        _svg_rect(0, h - 4, w * 3 // 4, 4, p["accent"], opacity=0.3),
    ]
    for i, r in enumerate([300, 240, 190, 150, 110, 70]):
        opacity = 0.02 + 0.03 * (i / 6)
        sw = 1 + 0.5 * i
        elems.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" '
                     f'stroke="{p["accent"]}" stroke-width="{sw}" opacity="{opacity}"/>')
    # Small filled circles on the outermost ring
    for angle_deg in [0, 45, 90, 135, 180, 225, 270, 315]:
        rad = math.radians(angle_deg)
        dot_x = cx + 300 * math.cos(rad)
        dot_y = cy + 300 * math.sin(rad)
        elems.append(_svg_circle(dot_x, dot_y, 3, p["accent"], 0.2))

    # Accent line
    elems.append(f'<line x1="80" y1="180" x2="200" y2="180" stroke="{p["accent"]}" stroke-width="3" opacity="0.5"/>')
    return _svg_base(p, title_lines, subtitle, w, h, elems)


# ── SVG Base Template ────────────────────────────────────────────────

_LAYOUTS = {
    "geometric": _cover_geometric,
    "network": _cover_network,
    "wave": _cover_wave,
    "data-bars": _cover_data_bars,
    "minimal": _cover_minimal,
    "rings": _cover_rings,
}


def _svg_base(p: dict, title_lines: list[str], subtitle: str, w: int, h: int, elements: list[str],
              brand: BrandConfig | None = None) -> str:
    """Render the SVG envelope with gradient defs, title, subtitle, and branding."""
    if brand is None:
        brand = BrandConfig.load()

    hf = brand.heading_font
    sf = brand.subtitle_font
    bf = brand.body_font
    mf = brand.meta_font

    t1 = title_lines[0] if title_lines else ""
    t2 = title_lines[1] if len(title_lines) > 1 else ""

    # Title position — dynamic based on number of lines
    t1_y = 240
    t2_y = t1_y + 58 if t2 else t1_y

    text_elems = [
        f'<text x="80" y="{t1_y}" font-family="{hf.get("family", "system-ui, -apple-system, sans-serif")}" '
        f'font-size="{hf.get("size", 48)}" font-weight="{hf.get("weight", 700)}" '
        f'fill="{p["text"]}" letter-spacing="{hf.get("letter_spacing", "-0.02em")}">{_esc(t1)}</text>',
    ]
    if t2:
        text_elems.append(
            f'<text x="80" y="{t2_y}" font-family="{sf.get("family", "system-ui, -apple-system, sans-serif")}" '
            f'font-size="{sf.get("size", 42)}" font-weight="{sf.get("weight", 400)}" '
            f'fill="{p["muted"]}" letter-spacing="{sf.get("letter_spacing", "-0.01em")}">{_esc(t2)}</text>'
        )

    # Subtitle at bottom
    if subtitle:
        text_elems.append(
            f'<text x="80" y="{h - 80}" font-family="{bf.get("family", "system-ui, -apple-system, sans-serif")}" '
            f'font-size="{bf.get("size", 18)}" font-weight="{bf.get("weight", 400)}" '
            f'fill="{p["muted"]}" opacity="0.6">{_esc(subtitle)}</text>'
        )

    # Brand / logo
    logo_text = brand.logo_text
    logo_opacity = brand.logo_opacity
    if logo_text and brand.logo_placement != "none":
        text_elems.append(
            f'<text x="80" y="{h - 48}" font-family="{mf.get("family", "system-ui, -apple-system, sans-serif")}" '
            f'font-size="{mf.get("size", 14)}" font-weight="{mf.get("weight", 300)}" '
            f'fill="{p["muted"]}" opacity="{logo_opacity}">{_esc(logo_text)}</text>'
        )

    all_elems = "\n  ".join(elements + text_elems)

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" style="stop-color:{p['bg1']}"/>
      <stop offset="100%" style="stop-color:{p['bg2']}"/>
    </linearGradient>
    <linearGradient id="accent-grad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" style="stop-color:{p['accent']};stop-opacity:0.15"/>
      <stop offset="100%" style="stop-color:{p['accent']};stop-opacity:0"/>
    </linearGradient>
  </defs>
  {all_elems}
</svg>"""


# ── Gemini AI backend ─────────────────────────────────────────────────


def _gemini_api_key() -> str | None:
    """Extract the Gemini API key from Hermes auth store."""
    auth_path = Path(os.path.expanduser("~/.hermes/auth.json"))
    if not auth_path.exists():
        return None
    try:
        data = json.loads(auth_path.read_text())
        pool = data.get("credential_pool", {}).get("gemini", [])
        if pool:
            return pool[0].get("access_token")
    except Exception:
        pass
    return None


def generate_with_gemini(
    prompt: str,
    title: str = "",
    brand: BrandConfig | None = None,
    retries: int = 1,
) -> tuple[str | None, str | None]:
    """Generate a cover image via Gemini (Google AI Studio).

    Uses gemini-2.5-flash-image with Image output modality.
    Auto-pads square outputs (Gemini's default) to 1200×630 landscape.

    Returns (filepath, prompt_used) or (None, error_message).
    """
    api_key = _gemini_api_key()
    if not api_key:
        return None, "Gemini API key not found (check ~/.hermes/auth.json)"

    if brand is None:
        brand = BrandConfig.load()

    try:
        from google import genai
        from PIL import Image as PILImage
        import io

        client = genai.Client(api_key=api_key)

        full_prompt = (
            "Generate a LinkedIn article cover image in LANDSCAPE format (1200x630 pixels).\n"
            f"{brand.gemini_prompt_block()}\n"
            f"{prompt}"
        )
        if title:
            full_prompt = f"For an article titled \"{title}\".\n" + full_prompt

        response = client.models.generate_content(
            model="gemini-2.5-flash-image",
            contents=full_prompt,
            config={"response_modalities": ["Text", "Image"]},
        )

        for part in response.candidates[0].content.parts:
            if part.inline_data and part.inline_data.mime_type.startswith("image/"):
                data_bytes = part.inline_data.data

                # Gemini outputs square 1024×1024 — convert to LinkedIn landscape
                img = PILImage.open(io.BytesIO(data_bytes))
                w, h = img.size
                target_w, target_h = 1200, 630
                target_ratio = target_w / target_h

                if abs(w / h - target_ratio) > 0.05:
                    scale = min(target_w / w, target_h / h)
                    new_w = int(w * scale)
                    new_h = int(h * scale)
                    img = img.resize((new_w, new_h), PILImage.LANCZOS)
                    canvas = PILImage.new("RGB", (target_w, target_h), (17, 24, 39))
                    x = (target_w - new_w) // 2
                    y = (target_h - new_h) // 2
                    canvas.paste(img, (x, y))
                    img = canvas

                buf = io.BytesIO()
                img.save(buf, format="PNG")
                data_bytes = buf.getvalue()

                digest = hashlib.md5(full_prompt.encode()).hexdigest()[:12]
                filename = f"cover_{digest}_{int(time.time())}.png"
                path = OUTPUT_DIR / filename
                path.write_bytes(data_bytes)
                log.info("Gemini cover saved: %s", path)
                return str(path), full_prompt

        return None, "Gemini returned no image part"

    except Exception as exc:
        err = str(exc)
        if "429" in err or "RESOURCE_EXHAUSTED" in err:
            log.info("Gemini quota exhausted — will try next backend")
            return None, "Gemini quota exhausted"
        log.info("Gemini image gen failed: %s", err)
        return None, str(exc)


# ── OpenRouter AI backend ─────────────────────────────────────────────


def generate_svg_cover(
    title: str,
    subtitle: str = "",
    palette: str = "dark",
    layout: str | None = None,
    brand: BrandConfig | None = None,
    article_type: str | None = None,
) -> tuple[str, str]:
    """Generate an SVG cover image with an editorial layout.

    Args:
        title: Blog post title
        subtitle: Optional subtitle/description
        palette: Color palette name (dark/warm/ocean/midnight/forest)
        layout: Optional layout name (geometric/network/wave/data-bars/minimal/rings).
                Defaults to a deterministic selection based on title hash,
                or the brand template mapping if article_type is provided.
        brand: Optional brand config.  Loaded from file if omitted.
        article_type: Article type for brand template mapping (analysis/opinion/...).

    Returns (filepath, prompt_string).
    """
    if brand is None:
        brand = BrandConfig.load()

    # Resolve palette — brand primary is the default if palette not specified
    if palette == "dark" and not layout and not article_type:
        palette = "dark"
    p = PALETTES.get(palette, brand.palette(palette))

    # Pick layout from article type template, then title hash, then brand default
    if layout is None:
        if article_type:
            tpl = brand.template_for(article_type)
            layout = tpl.get("layout", "minimal")
            palette = tpl.get("palette", palette)
            p = PALETTES.get(palette, brand.palette(palette))
        else:
            layout_names = list(_LAYOUTS.keys())
            idx = hashlib.md5(title.encode()).digest()[0] % len(layout_names)
            layout = layout_names[idx]

    layout_fn = _LAYOUTS.get(layout, _cover_geometric)
    title_lines = _wrap_title(title)
    svg = layout_fn(p, title_lines, subtitle, 1200, 630)

    digest = hashlib.md5(title.encode()).hexdigest()[:12]
    filename = f"cover_{digest}_{layout}_{int(time.time())}.svg"
    path = OUTPUT_DIR / filename
    path.write_text(svg)
    return str(path), f"SVG cover: {palette} palette, '{layout}' layout, '{title}'"


def generate_ai_cover(
    prompt: str,
    model: str = "google/gemini-3.1-flash-image-preview",
    width: int = 1200,
    height: int = 630,
) -> tuple[str | None, str | None]:
    """Generate a cover image via OpenRouter AI model.

    Returns (filepath, prompt_used) or (None, error_message) if it fails.
    """
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        return None, "No OPENROUTER_API_KEY set"

    try:
        from openai import OpenAI

        client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
        )

        resp = client.images.generate(
            model=model,
            prompt=prompt,
            n=1,
            size=f"{width}x{height}",
        )

        image_url = resp.data[0].url if resp.data else None
        if not image_url:
            return None, "No image URL in response"

        import requests

        img_resp = requests.get(image_url, timeout=30)
        img_resp.raise_for_status()

        digest = hashlib.md5(prompt.encode()).hexdigest()[:12]
        filename = f"cover_{digest}_{int(time.time())}.png"
        path = OUTPUT_DIR / filename
        path.write_bytes(img_resp.content)
        return str(path), prompt

    except Exception as exc:
        log.info("AI cover generation failed: %s", exc)
        return None, str(exc)


def generate_cover(
    title: str,
    subtitle: str = "",
    cover_prompt: str | None = None,
    prefer_ai: bool = False,
    palette: str = "dark",
    layout: str | None = None,
    article_type: str | None = None,
    brand: BrandConfig | None = None,
) -> dict[str, Any]:
    """Generate a cover image for a blog post.

    Pipeline: Gemini AI → OpenRouter AI → SVG fallback.
    If prefer_ai is True, tries Gemini first (direct Google AI Studio),
    then OpenRouter image models, then falls back to SVG.

    Args:
        layout: Optional layout override (geometric/network/wave/data-bars/minimal/rings).
        article_type: Article type for brand template mapping (analysis/opinion/...).
        brand: Optional brand config.  Loaded from file if omitted.
    """
    if brand is None:
        brand = BrandConfig.load()

    # Resolve layout + palette from article type if not explicitly set
    if layout is None and article_type:
        tpl = brand.template_for(article_type)
        layout = tpl.get("layout")
        palette = tpl.get("palette", palette)

    result: dict[str, Any] = {
        "title": title,
        "subtitle": subtitle,
        "palette": palette,
        "article_type": article_type,
    }

    if prefer_ai:
        prompt = cover_prompt or f"Minimal editorial illustration: {title}"

        # 1. Try Gemini AI (direct Google AI Studio)
        gemini_path, gemini_error = generate_with_gemini(prompt, title=title, brand=brand)
        if gemini_path:
            result["cover_path"] = gemini_path
            result["cover_type"] = "gemini"
            result["cover_prompt"] = prompt
            return result
        log.info("Gemini failed (%s), trying OpenRouter", gemini_error or "unknown")

        # 2. Try OpenRouter AI
        ai_path, ai_error = generate_ai_cover(prompt)
        if ai_path:
            result["cover_path"] = ai_path
            result["cover_type"] = "ai"
            result["cover_prompt"] = prompt
            return result
        log.info("OpenRouter failed (%s), falling back to SVG", ai_error or "unknown")

    # 3. SVG fallback (pass brand and article_type for template mapping)
    svg_path, svg_prompt = generate_svg_cover(
        title, subtitle, palette=palette, layout=layout,
        brand=brand, article_type=article_type,
    )
    result["cover_path"] = svg_path
    result["cover_type"] = "svg"
    result["cover_prompt"] = svg_prompt
    result["cover_palette"] = palette
    result["cover_layout"] = layout or "auto"
    return result


# ── CLI test ────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    title = sys.argv[1] if len(sys.argv) > 1 else "How AI Coding Agents Are Actually Being Used in Production"
    subtitle = sys.argv[2] if len(sys.argv) > 2 else "Field notes from engineering communities"

    print(f"Generating covers for: {title}")

    layout_names = list(_LAYOUTS.keys())
    for layout in layout_names:
        result = generate_cover(title, subtitle, palette="dark", layout=layout)
        print(f"  [{layout:>12}] {result['cover_type']} → {result['cover_path']}")

    print("\nDone — 6 layout variants generated.")
