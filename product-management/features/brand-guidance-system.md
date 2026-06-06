# Feature: Brand Guidance System

**Date:** 2026-06-06
**Status:** Shipped
**Sprint item:** Phase 1 — Foundation

---

## What It Does

Defines a unified visual identity for FeedFunnel cover images so both AI (Gemini) and SVG backends produce consistent, branded output. Controlled by a single `config/brand.yaml` — colors, typography, design rules, logo text, and article-type → layout/palette mappings.

## How It Works

### Flow: User → Config → Backend → Output

1. `BrandConfig` class loads `config/brand.yaml` once (cached)
2. `generate_cover()` receives `article_type` parameter (e.g. "analysis", "opinion")
3. BrandConfig resolves `article_type` → layout + palette from brand templates
4. **AI path (Gemini)**: `gemini_prompt_block()` compiles brand rules + palette → injected into Gemini prompt → auto-padded to 1200×630 via PIL
5. **SVG path**: `_svg_base()` replaces hardcoded fonts/logo with brand values; palette resolved from brand color dict
6. **Fallback**: if no `brand.yaml`, hardcoded defaults apply (backward compatible)

### Files Involved

| File | Role |
|------|------|
| `config/brand.yaml` | **New** — brand configuration (colors, typography, rules, templates, logo) |
| `src/cover_gen.py` | **Modified** — BrandConfig class (~100 lines), Gemini backend (~60 lines), brand wiring in all 3 backend paths |

### Brand Config Structure

- **Core**: `colors.primary`, `typography.heading_family`, `design_rules` (7 rules), `prohibited` (8 subjects)
- **Templates**: Per `article_type` (`analysis` → data-bars, `opinion` → rings, etc.)
- **Palettes**: Named palettes (`dark`, `midnight`, `ocean`, `warm`, `forest`) each with 5 color slots
- **Logo**: `logo_text`, `logo_opacity`

## Product Decisions

1. **YAML over JSON**: Human-editable, supports comments, PyYAML already in venv
2. **Gemini over OpenRouter for image gen**: OpenRouter endpoint returns 404. Gemini direct API via `google-genai` SDK works reliably
3. **Auto-padding 1024×1024 → 1200×630**: Gemini always returns square regardless of prompt. PIL center-crop + dark borders more reliable than hoping model respects landscape hints
4. **Single config file**: One `brand.yaml` drives both AI and SVG — no config drift between backends
5. **Backward compatibility**: Missing `brand.yaml` falls back to hardcoded defaults

## Known Limitations

- Gemini doesn't reliably follow the accent color hint — SVG path is pixel-perfect, AI path is approximate
- Article types beyond the 6 mapped ones fall back to "default" (minimal + dark)
