# Shop Reply Bot — Roadmap

## Standing rules (apply to every task)
- Free tools only. Never add a credit card. Never pay from the owner's pocket; any future cost is paid from client revenue only, after the first paying client.
- API keys and tokens never go in chat, screenshots, logs or the repo.
- Stop for my approval at the end of every step.
- Every public number (posts, site, CV, Mostaql) must be measured and honest. No speed or "24/7" claims.
- system_v4.txt is FROZEN until holdout3 has run on both v2 and v4.
- Keep at least 40% of the Groq daily quota in reserve. No evals on LinkedIn posting days.
- Any grader change needs a before/after note in docs/BUILD_LOG.md.
- The bot must never claim or imply it is a human.

## Phase 1 — Finish v4 (next)
1. Complete main-set run 3 on frozen v4: only the 7 missing questions (keep evals/results/groq-qwen-qwen3.8-27b_system_v4.partial.jsonl; don't use --fresh).
2. Run holdout3 (15 questions) once on system_v2 and once on system_v4. This is the clean test.
3. Report: main set (runs 1–3), old holdout, holdout2 (reference only, seen), holdout3 (clean). Flag the weaker tests (h3_07, h3_12).
4. Ship decision with me. If approved: merge prompt-v4 into main, set PROMPT_VERSION to system_v4, update the site, /stats, README and test counts everywhere, confirm live.
5. After shipping, unfreeze and fix the known issues found in reviews:
   - q13: free shipping is for orders OVER 2000, not "2000 or more".
   - Wording slips: "إيه" misuse (q21), "بيأخد" (q23), "تقترح عليك" (q27).
   - The "مش متاح" refusal phrase can match stock sentences; tighten it.
   Any prompt change after holdout3 means holdout3 becomes "seen"; record it.
6. Investigate why some calls report about double the prompt tokens.

## Phase 2 — Content and docs
7. Second LinkedIn post: v2 vs v4 before/after with honest caveats (which sets were seen, which were clean, the q31 human-claim fix).
8. Update: fact sheet, Lessons PDF, Mostaql description, README. (CV already updated on 11 Dec.)

## Phase 3 — Pricing research (no money spent)
9. Run questions.json and holdout3 on cheaper models as the PRIMARY model: Gemini 3.1 Flash-Lite and Groq gpt-oss-120b. Compare accuracy and estimated cost per 1,000 conversations with qwen3.8-27b. Respect the quota rule; spread runs over days if needed.

## Phase 4 — Multi-shop (one deployment, many shops)
10. Branch "multi-shop". Plan first, no code until approved.
    - shops/<slug>.json per shop (catalog, sizes, policies, brand name and color, owner's Telegram chat_id, Sheet ID, daily chat cap, "approved" flag).
    - Routes /s/<slug> and POST /api/<slug>/chat. Validate slug (letters, digits, dash) and 404 on unknown.
    - Isolation: Redis keys prefixed by slug; tickets to that shop's Sheet; alerts to that owner's chat_id; daily report loops over shops. No shop can see another's data.
    - "نسخة تجريبية" banner until approved.
    - midan13 stays the default demo; the live site must work unchanged.
    - Prompt becomes a shop-agnostic template: move every Midan-13 example out of the prompt into config.
    - Regression gate: midan13 must keep the same scores on questions.json and holdouts, or don't merge.
    - Auto-generated, code-graded smoke test per shop from templates (price, sold-out, item not sold, size from height/weight, shipping, wholesale handoff, complaint handoff). A shop must pass before its link is shared.
    - Config validator (schema check); invalid config = shop not loaded.
    - Langfuse traces tagged with the shop slug.
11. Onboarding: an intake Google Sheet template (Products / Size chart / Policies tabs) and `python scripts/new_shop.py <slug> --from-sheet <link>` that builds and validates the config and runs the smoke test. Target: under 30 minutes per shop.
12. Every conversation starts by stating it's an automated assistant (Meta requires disclosure where law requires it).

## Phase 5 — First real users
13. Pilot on CLIQUE (the owner's own brand): page link set as Instagram's built-in instant reply in Meta Business Suite. Measure for 2 weeks: conversations, night-time messages, handoffs, owner time saved.
14. Five free 14-day pilots with small Egyptian clothing brands on Instagram ("السعر في الخاص" brands). Outreach: build a demo with their real products, send a 30-second screen recording plus a short DM. Log every reply and objection.

## Phase 6 — Selling (only after pilots)
15. Pricing hypothesis to test with pilots: setup 1,500 EGP; Starter 900 EGP/month (500 conversations); Growth 1,800 EGP/month (2,000 conversations). Only finalise after Phase 3 costs and pilot feedback. Growth loses money on qwen3.8-27b at full use unless a cheaper model is proven.
16. Hosting: Vercel Hobby is non-commercial only. Before the first paying client, either move to Vercel Pro (paid from client revenue) or a host that allows commercial use for free. Decide then.
17. Option: client brings their own Groq key (BYOK) so model costs are theirs.

## Phase 7 — Channels and growth (later)
18. Instagram DM integration (Instagram API with Instagram Login; App Review and business verification needed for other brands' accounts). Then WhatsApp Cloud API. Same "brain", new channel adapters.
19. Shop owner self-service page to edit products (move configs from files to a database).
20. More products for the SAME audience (online shops): invoice agent, WhatsApp order confirmations. No new industries until 5 paying clients.
21. Content: an Instagram page aimed at shop owners (not general tech), 2 videos a week for 6 weeks, starting after the CLIQUE pilot gives real numbers.

## Housekeeping and deferred
22. Delete D:\secrets\vercel-values.txt (owner does this manually).
23. Delete the old day5-tickets branch on GitHub.
24. Add .vscode/ handling check (it should already be in .gitignore).
25. Deferred: per-visitor demo limit seemed to reset on refresh; investigate later.
