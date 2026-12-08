---
name: midan13-modern-saas-ui
description: Design system and implementation guide for the Midan 13 WhatsApp AI Shop Bot website — pairing a dark grainy emerald-aqua (or cobalt-ice) Modern SaaS aurora canvas and smoked-glass cards with an authentic white-themed RTL Arabic WhatsApp chat interface. Use when building, redesigning, or extending the web app, landing page, or marketing assets.
---

# Midan 13 — Modern SaaS Design Skill

## 1. Visual Direction & Core Principle

**"Dark Luminous SaaS Stage × Crisp White Product UI"**

- **Outer stage**: Deep pitch-black base sculpted by large, heavily blurred diagonal silk-mesh aurora ribbons (Emerald-Aqua default, or Cobalt-Ice alternate) + tactile monochrome analog film grain.
- **Typography protection**: A deep, velvety dark shadow pocket sits behind the Arabic copy and glass cards so all text achieves high contrast (> 10:1), while the brightest luminous mesh glows around the **White-Themed WhatsApp UI** to frame the interactive product.
- **Product contrast**: The embedded WhatsApp simulator is **always white/light-themed** (`#008069` header, `#efeae2` chat canvas, `#ffffff` / `#d9fdd3` bubbles) housed inside a translucent frosted glass bezel. Never put a dark-themed chat window on top of a dark stage.
- **Arabic-first RTL**: Entire page uses `<html lang="ar" dir="rtl">`. On desktop, editorial copy & proof metrics sit on the **right**, and the interactive live WhatsApp chat sits on the **left**.

---

## 2. Color Tokens

### A. Emerald-Aqua Palette (Default — Recommended for WhatsApp)
```css
:root {
  /* Stage & Mesh */
  --bg-void: #020807;
  --mesh-bright: #46f7da;
  --mesh-mid: #10b99c;
  --mesh-deep: #0a7460;
  --mesh-shadow-pocket: #020a09;

  /* Smoked Glass Surfaces */
  --glass-bg: rgba(4, 12, 11, 0.78);
  --glass-bg-strong: rgba(4, 12, 11, 0.84);
  --glass-border: rgba(255, 255, 255, 0.16);
  --glass-sheen: rgba(255, 255, 255, 0.14);

  /* Typography on Dark */
  --fg-primary: #ffffff;
  --fg-secondary: rgba(244, 248, 250, 0.88);
  --fg-muted: #d8e6e3;
  --fg-mono-accent: #5efce4;
  --fg-mono-soft: #99f6e4;

  /* Headline Accent Gradient */
  --grad-accent: linear-gradient(90deg, #67ffe6 0%, #34ebc9 52%, #e6fffb 100%);

  /* Translucent Product Bezel */
  --bezel-bg: rgba(255, 255, 255, 0.13);
  --bezel-border: rgba(255, 255, 255, 0.30);
  --bezel-sheen: rgba(255, 255, 255, 0.38);
}
```

### B. Cobalt-Ice Alternate Palette (Optional Theme Variant)
```css
.theme-cobalt {
  --bg-void: #03060f;
  --mesh-bright: #e0eeff;
  --mesh-mid: #4b83f2;
  --mesh-deep: #133da8;
  --mesh-shadow-pocket: #03060f;

  --glass-bg: rgba(5, 10, 24, 0.80);
  --glass-bg-strong: rgba(5, 10, 24, 0.86);
  --fg-muted: #dbe4f3;
  --fg-mono-accent: #93c5fd;
  --grad-accent: linear-gradient(90deg, #93c5fd 0%, #dbeafe 55%, #ffffff 100%);
}
```

### C. White-Themed WhatsApp UI Tokens (Inside the Glass Bezel)
```css
.wa-app {
  --wa-header: #008069;
  --wa-header-text: #ffffff;
  --wa-chat-bg: #efeae2;
  --wa-bubble-bot: #ffffff;
  --wa-bubble-user: #d9fdd3;
  --wa-text: #111b21;
  --wa-muted: #667781;
  --wa-bar-bg: #f0f2f5;
  --wa-input-bg: #ffffff;
  --wa-chip-bg: #ffffff;
  --wa-chip-border: #d1d7db;
  --wa-send: #00a884;
  --wa-error-bg: #fde8e8;
}
```

---

## 3. Aurora Silk Mesh + Analog Film Grain Recipe

Do **not** use flat CSS linear gradients or harsh neon radial circles. Build depth with 4 heavily blurred organic ellipses (`blur(85px–140px)`) inside a fixed, `pointer-events: none` backdrop layer, topped with subtle monochrome noise.

```html
<div class="mesh-layer" aria-hidden="true">
  <div class="blob-1"></div>
  <div class="blob-2"></div>
  <div class="blob-3"></div>
  <div class="blob-4"></div>
</div>
<div class="grain-layer" aria-hidden="true"></div>
```

```css
.mesh-layer {
  position: fixed;
  inset: -120px;
  pointer-events: none;
  z-index: 0;
  background: var(--bg-void);
  overflow: hidden;
}

/* Primary luminous aurora behind top-left (WhatsApp side in RTL) */
.mesh-layer .blob-1 {
  position: absolute;
  width: 72vw;
  height: 76vh;
  left: -10vw;
  top: -14vh;
  background: radial-gradient(ellipse at center, #46f7da 0%, #10b99c 40%, rgba(6, 78, 63, 0) 74%);
  filter: blur(125px);
  transform: rotate(-16deg);
  opacity: 0.88;
}

/* Secondary silk glow beneath bottom-left of WhatsApp frame */
.mesh-layer .blob-2 {
  position: absolute;
  width: 55vw;
  height: 60vh;
  left: 4vw;
  bottom: -18vh;
  background: radial-gradient(ellipse at center, #2ae8c6 0%, #0a7460 48%, rgba(2, 16, 13, 0) 78%);
  filter: blur(130px);
  transform: rotate(-12deg);
  opacity: 0.72;
}

/* CRITICAL: Velvet dark shadow pocket behind right typography column */
.mesh-layer .blob-3 {
  position: absolute;
  width: 64vw;
  height: 92vh;
  right: -6vw;
  top: 4vh;
  background: radial-gradient(ellipse at center, #020a09 0%, #030e0c 58%, transparent 86%);
  filter: blur(85px);
  opacity: 0.96;
}

/* Subtle far bottom-right rim glow */
.mesh-layer .blob-4 {
  position: absolute;
  width: 38vw;
  height: 40vh;
  right: -10vw;
  bottom: -18vh;
  background: radial-gradient(ellipse at center, #18c4a6 0%, #08594a 50%, transparent 76%);
  filter: blur(120px);
  opacity: 0.56;
}

/* Tactile analog film grain overlay */
.grain-layer {
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 2;
  opacity: 0.11;
  mix-blend-mode: overlay;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='220' height='220'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.82' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E");
}
```
*(For the Cobalt-Ice theme, increase grain visibility slightly to `opacity: 0.18; mix-blend-mode: soft-light;` to match heavy editorial film grain.)*

---

## 4. Typography & Mandatory Arabic RTL Rules

### Fonts
Load from Google Fonts:
- **UI & Editorial Arabic**: `IBM Plex Sans Arabic` (weights `400, 500, 600, 700`)
- **Metrics, URLs, Tech Stack, Debug**: `IBM Plex Mono` (weights `400, 500, 600`)
- **Inside WhatsApp Simulator**: `"Segoe UI", Tahoma, "IBM Plex Sans Arabic", Arial, sans-serif` (keeps authentic WhatsApp feel)

### Critical Arabic Rules (DO NOT VIOLATE)
1. **NEVER use negative `letter-spacing` on Arabic text.** Always set `letter-spacing: 0;` — negative tracking breaks cursive ligatures and causes Arabic dots (`نقط` on `ي`, `ت`, `ق`, `ة`) to shift and overlap.
2. **Use generous display `line-height` (`1.36–1.42`)** on Arabic headings so descender dots (`ي` / `ق` / `ن`) on line 1 never collide with ascenders (`ا` / `ل` / `ك`) on line 2.
3. **Protect gradient-clipped Arabic descenders**: Whenever applying `background-clip: text` to Arabic spans, add `padding-bottom: 6px;` so lower dots are never clipped.
4. **Isolate LTR metrics & comparisons inside RTL prose**: Always wrap numbers/operators like `< 1s`, `96.8%`, or URLs in `dir="ltr"` with `unicode-bidi: isolate;` so `< 1s` never flips to `> 1s`!

```css
.headline {
  font-size: clamp(2.25rem, 4.2vw, 4.5rem);
  font-weight: 700;
  line-height: 1.38;
  letter-spacing: 0;
  color: var(--fg-primary);
}

.headline .accent {
  background: var(--grad-accent);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  padding-bottom: 6px;
}

.metric-num {
  font-family: "IBM Plex Mono", Consolas, monospace;
  direction: ltr;
  unicode-bidi: isolate;
  display: inline-block;
}
```

---

## 5. Smoked Glassmorphism Surface System

Never use pale white translucent glass (`rgba(255, 255, 255, 0.08)`) over bright emerald/blue mesh — the aurora bleeds through and washes out the text. Always use **smoked dark glass**:

```css
.glass-card {
  background: var(--glass-bg);
  border: 1px solid var(--glass-border);
  backdrop-filter: blur(22px);
  -webkit-backdrop-filter: blur(22px);
  border-radius: 18px;
  box-shadow:
    0 12px 32px rgba(0, 0, 0, 0.35),
    inset 0 1px 0 var(--glass-sheen);
}

.glass-pill {
  display: inline-flex;
  align-items: center;
  padding: 9px 18px;
  border-radius: 999px;
  background: var(--glass-bg);
  border: 1px solid rgba(255, 255, 255, 0.18);
  backdrop-filter: blur(18px);
  box-shadow: inset 0 1px 0 var(--glass-sheen);
  font-size: 0.95rem;
  font-weight: 500;
  color: var(--fg-primary);
}
```

---

## 6. Translucent Bezel + Interactive White WhatsApp Component

Wrap the live chat interface in a bright translucent outer glass bezel so it floats cleanly above the dark aurora:

```css
.chat-bezel {
  border-radius: 28px;
  padding: 12px;
  background: var(--bezel-bg);
  border: 1px solid var(--bezel-border);
  backdrop-filter: blur(22px);
  -webkit-backdrop-filter: blur(22px);
  box-shadow:
    0 42px 100px rgba(0, 0, 0, 0.58),
    0 12px 30px rgba(0, 0, 0, 0.30),
    inset 0 1px 0 var(--bezel-sheen);
  display: flex;
  flex-direction: column;
}

.chat-screen {
  flex: 1;
  border-radius: 18px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  background: var(--wa-chat-bg);
}
```

### Key WhatsApp UI Details to Preserve
- **Header (`#008069`)**: Circular white avatar (`١٣` in `#008069`), title `ميدان ١٣`, subtitle `خدمة العملاء · بيرد عليك بوت`, and `debug` toggle checkbox (`accent-color: #25d366`) aligned via `margin-inline-start: auto`.
- **Disclaimer pill (`.day`)**: Centered white pill (`#ffffff`, muted `#667781`, `border-radius: 8px`, subtle shadow).
- **Bubbles**:
  - Bot (`.row.bot`, `align-self: flex-start` = right in RTL): `#ffffff`, `border-radius: 8px; border-top-right-radius: 0;`.
  - User (`.row.user`, `align-self: flex-end` = left in RTL): `#d9fdd3`, `border-radius: 8px; border-top-left-radius: 0;`.
  - Typing state (`.typing .bubble`): `بيكتب…` in italic `--wa-muted`.
  - Handoff notice (`.note`): `تم تحويل المحادثة لموظف` below bot bubble in `#008069` (`font-weight: 600`).
  - Debug line (`.debug`): Hidden unless `body.show-debug`, `direction: ltr; text-align: left; font-family: "IBM Plex Mono", Consolas, monospace; font-size: 11.5px; color: #667781;`.
- **Composer bar (`#f0f2f5`)**: White pill input (`border-radius: 22px`), circular `#00a884` send button with RTL-flipped SVG (`transform: scaleX(-1)`), and wrap-row of white quick-reply chips (`border: 1px solid #d1d7db; border-radius: 16px;`).

---

## 7. Responsive Web App Layout Architecture

### Desktop (`>= 1024px`) — Split Live-Demo Hero (`100dvh` or Hero + Sections)
- Container: `max-width: 1360px; margin: 0 auto; padding: 32px 48px;`
- Two-column RTL grid: `grid-template-columns: minmax(420px, 1fr) minmax(480px, 560px); gap: 56px; align-items: center;`
  - **Right column**: Top glass pill (`مساعد واتساب ذكي للمتاجر الإلكترونية`), bold Arabic headline with mint gradient accent, concise 1–2 line subtitle, 3 smoked-glass stat cards (`96.8%` دقة · `< 1s` زمن الرد · `24/7` توافر), and subtle feature/tech-stack drawer or scroll section below.
  - **Left column**: Sticky / full-height (`height: min(820px, calc(100dvh - 64px))`) translucent glass bezel containing the **live, immediately interactive White WhatsApp simulator**.

### Mobile (`< 1024px`) — Chat-First or Compact Hero
- On mobile, prioritize immediate interactivity:
  - Option A (Demo-first): Compact dark aurora header bar (title + `96.8% · < 1s` badge) at top, followed immediately by the live White WhatsApp chat (`height: 75dvh`) with a collapsible "عن المشروع / التقنيات" section below.
  - Reduce `.chat-bezel` padding to `6px` and `border-radius: 18px` so the chat maximizes screen width, and add `padding-bottom: max(8px, env(safe-area-inset-bottom))` to `.wa-bar`.

---

## 8. Anti-Slop Guardrails (Checklist for Developers)

- **DO** keep the WhatsApp chat strictly white/light-themed for high contrast against the dark aurora stage.
- **DO** keep the dark shadow pocket (`blob-3`) behind all headline and glass-card text.
- **DO** keep `letter-spacing: 0` and `line-height >= 1.38` on Arabic headings.
- **DO** isolate `< 1s`, `96.8%`, and English tech names with `dir="ltr"` + `unicode-bidi: isolate`.
- **DON'T** add tech gridline backgrounds, neon glowing outlines around chat bubbles, or floating tooltip stickers overlapping the UI.
- **DON'T** use pale white-tinted glass over bright green/blue mesh — always use smoked dark glass (`rgba(4, 12, 11, 0.78+)`).
- **DON'T** use flat monochrome `#000000` + `#ffffff` without the sculpted silk aurora mesh and subtle grain.
