"""Cover image generation for blog posts.

Tries AI image generation via OpenRouter first. Falls back to
programmatic SVG generation (free, deterministic, no API key needed).
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger("cover_gen")

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "covers"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ── SVG cover template ──────────────────────────────────────────────


def _svg_cover(
    title: str,
    subtitle: str = "",
    palette: str = "dark",
    width: int = 1200,
    height: int = 630,
) -> str:
    """Generate a clean editorial SVG cover image.

    Palettes: 'dark', 'warm', 'ocean', 'midnight', 'forest'
    """
    palettes = {
        "dark": {"bg1": "#0f172a", "bg2": "#1e293b", "accent": "#38bdf8", "text": "#f1f5f9", "muted": "#94a3b8"},
        "warm": {"bg1": "#1c1917", "bg2": "#292524", "accent": "#f97316", "text": "#fafaf9", "muted": "#a8a29e"},
        "ocean": {"bg1": "#082f49", "bg2": "#0c4a6e", "accent": "#22d3ee", "text": "#f0f9ff", "muted": "#7dd3fc"},
        "midnight": {"bg1": "#020617", "bg2": "#0f172a", "accent": "#a78bfa", "text": "#f8fafc", "muted": "#94a3b8"},
        "forest": {"bg1": "#052e16", "bg2": "#14532d", "accent": "#4ade80", "text": "#f0fdf4", "muted": "#86efac"},
    }
    p = palettes.get(palette, palettes["dark"])

    lines = title.split(". ")
    title_line1 = lines[0] if lines else title
    title_line2 = ". ".join(lines[1:3]) if len(lines) > 1 else ""

    # Truncate if too long
    if len(title_line1) > 50:
        title_line1 = title_line1[:47] + "..."
    if len(title_line2) > 50:
        title_line2 = title_line2[:47] + "..."

    def _esc(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" style="stop-color:{p['bg1']}"/>
      <stop offset="100%" style="stop-color:{p['bg2']}"/>
    </linearGradient>
    <linearGradient id="accent" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" style="stop-color:{p['accent']};stop-opacity:0.15"/>
      <stop offset="100%" style="stop-color:{p['accent']};stop-opacity:0"/>
    </linearGradient>
  </defs>
  <rect width="{width}" height="{height}" fill="url(#bg)"/>
  <rect x="0" y="0" width="{width}" height="6" fill="{p['accent']}"/>
  <rect x="0" y="{height - 4}" width="{width * 3 // 4}" height="4" fill="{p['accent']}" opacity="0.3"/>
  <circle cx="{width - 100}" cy="100" r="{width // 4}" fill="{p['accent']}" opacity="0.03"/>
  <circle cx="{width + 50}" cy="{height + 50}" r="{width // 3}" fill="{p['accent']}" opacity="0.04"/>
  <text x="80" y="220" font-family="system-ui, -apple-system, sans-serif" font-size="52" font-weight="700" fill="{p['text']}" letter-spacing="-1">{_esc(title_line1)}</text>
  {f'<text x="80" y="290" font-family="system-ui, -apple-system, sans-serif" font-size="36" font-weight="400" fill="{p["muted"]}" letter-spacing="-0.5">{_esc(title_line2)}</text>' if title_line2 else ''}
  <text x="80" y="{height - 80}" font-family="system-ui, -apple-system, sans-serif" font-size="18" font-weight="400" fill="{p['muted']}" opacity="0.6">{_esc(subtitle)}</text>
  <text x="80" y="{height - 48}" font-family="system-ui, -apple-system, sans-serif" font-size="14" font-weight="300" fill="{p['muted']}" opacity="0.4">FeedFunnel</text>
</svg>"""


def generate_svg_cover(
    title: str,
    subtitle: str = "",
    palette: str = "dark",
) -> tuple[str, str]:
    """Generate an SVG cover image and save to disk.

    Returns (filepath, prompt_string) where filepath is the SVG path.
    """
    svg = _svg_cover(title, subtitle, palette=palette)
    digest = hashlib.md5(title.encode()).hexdigest()[:12]
    filename = f"cover_{digest}_{int(time.time())}.svg"
    path = OUTPUT_DIR / filename
    path.write_text(svg)
    return str(path), f"SVG cover: {palette} palette, '{title}'"


# ── AI image generation via OpenRouter ──────────────────────────────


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

        # Download the image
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


# ── unified cover generation ────────────────────────────────────────


def generate_cover(
    title: str,
    subtitle: str = "",
    cover_prompt: str | None = None,
    prefer_ai: bool = False,
    palette: str = "dark",
) -> dict[str, Any]:
    """Generate a cover image for a blog post.

    If prefer_ai is True and an API key is available, tries AI generation first.
    Falls back to SVG rendering.
    """
    result: dict[str, Any] = {
        "title": title,
        "subtitle": subtitle,
        "palette": palette,
    }

    ai_path = None
    if prefer_ai:
        prompt = cover_prompt or f"Minimal editorial illustration: {title}"
        ai_path, ai_error = generate_ai_cover(prompt)
        if ai_path:
            result["cover_path"] = ai_path
            result["cover_type"] = "ai"
            result["cover_prompt"] = prompt
            return result
        log.info("AI cover failed, falling back to SVG")

    # SVG fallback
    svg_path, svg_prompt = generate_svg_cover(title, subtitle, palette=palette)
    result["cover_path"] = svg_path
    result["cover_type"] = "svg"
    result["cover_prompt"] = svg_prompt
    result["cover_palette"] = palette
    return result


# ── CLI test ────────────────────────────────────────────────────────


if __name__ == "__main__":
    import sys

    title = sys.argv[1] if len(sys.argv) > 1 else "How AI Coding Agents Are Actually Being Used in Production"
    subtitle = sys.argv[2] if len(sys.argv) > 2 else "Field notes from engineering communities"

    print(f"Generating cover for: {title}")
    result = generate_cover(title, subtitle, palette="dark")
    print(f"  Cover type: {result['cover_type']}")
    print(f"  Saved to: {result['cover_path']}")

    result2 = generate_cover(title, subtitle, palette="warm")
    print(f"  Warm variant: {result2['cover_path']}")