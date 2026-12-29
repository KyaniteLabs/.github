# GitHub Surface Design System — KyaniteLabs & Simon Gonzalez De Cruz

**Status:** approved (synthesized directly from shipped canonical systems — zero improvisation)  
**Version:** 1.0 (2026-12-28)  
**Scope:** Shared visual, motion, and conversion architecture across `simongonzalezdc/simongonzalezdc`, `KyaniteLabs/.github`, and flagship public repositories on Forgejo (`git.kyanitelabs.tech`) and GitHub.

---

## 1. Canonical Lineage (Zero Reinvention)

Every token, geometric cut, surface, and artwork rule in this system inherits directly from shipped operator systems:

| Source Canon | What It Owns |
| --- | --- |
| `kyanitelabs.tech` (`kyanite-system.css` + `portfolio.css`) | Outer lab frame, void/basalt grounds, `#293941` hairlines, `8px` panel radius, 45° chamfered amber CTAs, 4-segment mineral micro-spectrum bar, cyan `32×2` eyebrow rules, 3-column portfolio gallery rhythm |
| `kyanitelabs.tech/static/brand/` (`kyanite-voronoi-*.svg`, `portfolio/*.webp`, `icons/*-512.png`, `kyanitelabs-mark-primary-transparent-v2.png`, `simon-gonzalez-de-cruz-portrait.jpg`) | Real mineral Voronoi fields, 3D tactile product panels, 512px product icons, iridescent crystal `K` mark, founder portrait |
| `KyaniteLabs/SandRunes/DESIGN-SYSTEM.md` (v6.2) | Optical Vernier crosshairs (`⊕`), precision instrument headers, real hardware proof bars, 45° chamfer discipline |
| `KyaniteLabs/kinocut/docs/DESIGN-SYSTEM.md` | Verified contrast floors across dark and light surfaces, honest proof receipts over demo hype |
| `PuenteWorks/DESIGN-SYSTEM.md` | Human editorial authority, plain-language outcome copy, transparent fixed prices, visible approval boundaries, zero invented quotes or fake stats |
| `KyaniteLabs/kyanite-landing/static/css/product-design.css` | Per-product documented grounds preserved inside each product's own artwork panel — never color-washed into homogenous SaaS cards |

**North Star (one line):**  
> *Kyanite Voronoi Index + Documented Product Grounds* — KyaniteLabs owns the obsidian basalt frame, Voronoi crystal geometry, 4-segment mineral spectrum, and optical measurement chrome; each product speaks through its own real 3D artwork panel and documented material palette; PuenteWorks grounds the human consulting and hiring voice in plain language and transparent pricing.

---

## 2. Canonical Token Table

### Surfaces & Ink (from `kyanite-system.css` + `portfolio.css`)

| Token | Hex | Role |
| --- | --- | --- |
| `--void` | `#05070B` | Deep outer obsidian ground for hero, cards, and instrument plates |
| `--basalt-card` | `#07131B` | Primary card & panel surface (`.work` in `portfolio.css`) |
| `--basalt-elevated` | `#0B131D` | Header strips, terminal chrome, inset proof tiles |
| `--line` | `#293941` | 1px structural panel border and section divider |
| `--text` | `#F3F8FF` | Primary headings and metric numerals (≥15:1 contrast on `#07131B`) |
| `--text-2` | `#C3D4E2` | Body prose and table copy (≥11:1 contrast on `#07131B`) |
| `--muted-2` | `#A8B8C5` | Secondary captions, timestamps, coordinates, `↗` indicators (≥8:1) |

### Semantic Accents (Strict Role Assignment — Never Rainbow Soup)

| Token | Hex | Assigned Job |
| --- | --- | --- |
| `--cyan` | `#00FFE6` | Eyebrow rules (`32×2`), product titles, primary links, primary telemetry bar |
| `--amber` | `#FFD11A` | 45° chamfered primary CTAs, fixed-price setup/consulting highlights, active nav |
| `--magenta` | `#FF1A6E` | Reserved strictly for the **Dec 4 Rig Replacement / Sponsor Heart** beacon + 4-segment spectrum |
| `--green` | `#7EDBA5` | Verified pass receipts (`✓`), live availability beacons, certified benchmark floors |
| `--blue` | `#087DCC` | Secondary structural links, Forgejo/GitHub utility accents |

### Voronoi Facet Palette (verbatim from `kyanite-voronoi-field.svg`)

- Facet cyan `#58D4DF` (stroke `0.18–0.24`, fill `0.08–0.10`)
- Facet amber `#E7C45C` (stroke `0.14–0.17`, fill `0.08–0.10`)
- Facet magenta `#E34F7C` (stroke `0.11–0.13`, fill `0.08–0.10`)
- Facet ice `#CAE0EA` (stroke `0.09–0.12`, fill `0.08`)

---

## 3. Structural & Motion Rules (GitHub-Safe)

1. **Pure Native SVG + Embedded Assets Only:** No `<foreignObject>`, no `<script>`, no external `@import` fonts, no external `<image href="https://...">` inside SVGs (GitHub's image proxy strips them; embed small optimized raster marks via base64 data URI when needed inside an SVG, or reference `https://kyanitelabs.tech/static/brand/...` directly in Markdown `<img>` tags).
2. **Frame-0 Visibility Invariant:** Never start content at `opacity: 0`. Every chart bar, terminal command, and proof numeral renders at full clarity on frame 0; motion adds living optical shimmer, Voronoi refraction breath, active spotlight glides, and beacon pulses.
3. **Reduced Motion:** Every animated SVG includes `@media (prefers-reduced-motion: reduce)` freezing all animations on their crisp default frame.
4. **Signature Motifs:**
   - **4-Segment Kyanite Micro-Spectrum** (`#00FFE6` · `#FFD11A` · `#FF1A6E` · `#087DCC`) on top rails and dividers.
   - **45° Chamfered Amber CTA** (`polygon(...)` clipped bottom-left & top-right corners) for primary actions.
   - **Cyan Eyebrow Rule** (`32×2` bar + uppercase tracked monospace label).
   - **Real 3-Column Portfolio Gallery** displaying canonical `https://kyanitelabs.tech/static/brand/portfolio/<slug>.webp` (or `.png`) panels, and **Real Icon Plugin Rows** using `/static/brand/icons/<slug>-512.png`.
5. **Contrast Across GitHub Dark (`#0d1117`) & Light (`#ffffff`):** Obsidian basalt plates (`#05070B` / `#07131B`) framed by `#293941` hairlines read cleanly on both dark and light GitHub canvases without washed-out borders.

---

## 4. Refusals (What This System Will Never Use)

- No generic indigo/violet AI gradients or glassmorphic SaaS blobs.
- No flaky third-party GitHub stat widgets (`github-readme-stats`, `readme-typing-svg`, visitor counters).
- No invented quotes, synthetic benchmarks, or placeholder product badges.
- No automated `Simon Gonzalez De Cruz (profile)` boilerplate text (the `s-plus-geo` regression canary stays invisible while authentic content clears the S+ ≥ 85/80/80 floor).
- No broken links, private repository leaks, or retired pre-rebrand handles/packages.
