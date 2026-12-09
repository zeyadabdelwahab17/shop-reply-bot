# Egyptian-Arabic Shop Reply Bot

[![tests](https://github.com/zeyadabdelwahab17/shop-reply-bot/actions/workflows/tests.yml/badge.svg)](https://github.com/zeyadabdelwahab17/shop-reply-bot/actions/workflows/tests.yml)

## The problem
Small Egyptian online clothing shops get the same questions all day on Instagram and WhatsApp: "بكام؟", "متاح لارج؟", "الشحن كام؟".
Owners answer by hand, so customers wait for hours and many leave before they get a reply.
This bot answers in Egyptian Arabic using only the shop's own info. When it doesn't know, it hands the chat to a person instead of guessing.

## 6-day plan
- **Day 1 ✅:** data and repo setup (shop info file, 30 test questions, data tests)
- **Day 2 ✅:** the bot (FastAPI, free LLMs with a fallback chain: Groq → Gemini) and a WhatsApp-style chat page
- **Day 3 ✅:** evals (31 questions, deterministic grading), MLflow to compare prompt versions, CI (GitHub Actions)
- **Day 4:** held-out eval, deploy to Vercel (Hobby, serverless), monitoring with Langfuse, public stats page, demo limits
- **Day 5:** handoff tickets (customer phone, Google Sheet, Telegram alerts, daily report)
- **Day 6:** full README, demo video script, LinkedIn post

The engineering journal is in [docs/BUILD_LOG.md](docs/BUILD_LOG.md).

> The shop "Midan 13" (ميدان ١٣) and all its data are fictional.

## Hosting
The app runs on **Vercel** (Hobby plan, serverless): see `vercel.json`. `render.yaml` is **unused**: Render's free plan asked for a credit card.

## Privacy
This is a public demo. The chat page tells visitors not to type a real phone number (use `01000000000`).
- **Phone numbers and the conversation text** of a handoff ticket go to one private Google Sheet (shared only
  with the service account) and, for urgent tickets, to the owner's private Telegram chat. Sheet rows older
  than 7 days are deleted by the daily job.
- **Never in logs or monitoring:** request logs and Langfuse traces hold only metadata (model, latency,
  handoff flag, ticket id, category, priority). No message text, no phone, no IP.
- **Models never see a phone number:** numbers are masked in the message and in the chat history before any
  model call.
- **Upstash (shared store):** "waiting for a phone number" state for 15 minutes (no text, hashed session id),
  demo counters keyed by a salted hash of the visitor's IP.
- **One exception:** if a ticket can't be written to the sheet (or its Telegram alert fails), the whole ticket,
  phone and conversation included, waits in Upstash so it isn't lost. It is retried at most once a minute
  and by the daily job, deleted as soon as it is sent, and expires after 48 hours at the latest
  (then only its ticket id is logged as lost).
