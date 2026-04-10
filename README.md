# CompetitorPulse

**Competitor website change monitor with instant alerts.**

Stop manually checking competitor websites. CompetitorPulse monitors any URL at a configurable interval, detects content changes (pricing updates, new features, landing page copy, job postings), generates a diff, and sends instant alerts via email or webhook.

---

## Problem It Solves

Product teams and marketers manually check 5–20 competitor pages weekly. A pricing change or new feature launch can be missed for days. Existing tools like Visualping cost $10-25/mo per site and are consumer-focused. CompetitorPulse is built for product teams and agencies managing multiple competitors.

---

## Features

- **Multi-target monitoring** — track any number of competitor URLs
- **CSS selector scoping** — watch only a specific section (e.g. `.pricing-table`) to reduce noise
- **Change detection** — SHA-256 hash comparison with unified diff generation
- **Instant alerts** — email notifications with color-coded diff preview
- **Webhook support** — POST change events to Slack, Discord, Zapier, or any endpoint
- **Snapshot history** — keep last 10 snapshots per target for comparison
- **Configurable intervals** — check as often as every 5 minutes
- **Dashboard** — see all targets, last check time, and change count at a glance
- **Tag system** — organize targets by category (pricing, features, blog, jobs)
- **Competitor groups** — bundle related targets together

---

## Tech Stack

- **Python 3.11+**
- **FastAPI** — REST API & monitoring server
- **APScheduler** — interval-based scraping jobs
- **HTTPX** — async HTTP requests
- **BeautifulSoup4** — HTML parsing & noise removal
- **Python difflib** — unified diff generation
- **SMTP** — email alerts
- **JSON file storage** — zero-setup (swap for Redis + PostgreSQL in production)

---

## Installation

```bash
git clone https://github.com/Everaldtah/competitor-pulse
cd competitor-pulse
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --host 0.0.0.0 --port 8002 --reload
```

Open `http://localhost:8002`.

---

## Usage

### Add a monitoring target

```bash
curl -X POST http://localhost:8002/api/targets \
  -H "Content-Type: application/json" \
  -d '{
    "target_id": "stripe-pricing",
    "name": "Stripe — Pricing Page",
    "url": "https://stripe.com/pricing",
    "selector": ".pricing-table",
    "check_interval_minutes": 60,
    "alert_email": "product@yourcompany.com",
    "webhook_url": "https://hooks.slack.com/services/YOUR/WEBHOOK/URL",
    "tags": ["pricing", "competitor"],
    "active": true
  }'
```

### Trigger a manual check

```bash
curl -X POST http://localhost:8002/api/check \
  -H "Content-Type: application/json" \
  -d '{"target_id": "stripe-pricing", "force": true}'
```

### View recent changes

```bash
curl http://localhost:8002/api/changes?days=7
```

### View snapshots

```bash
curl http://localhost:8002/api/snapshots/stripe-pricing
```

---

## Webhook Payload

When a change is detected, CompetitorPulse POSTs this JSON to your webhook URL:

```json
{
  "event": "change_detected",
  "target_id": "stripe-pricing",
  "target_name": "Stripe — Pricing Page",
  "url": "https://stripe.com/pricing",
  "detected_at": "2024-11-08T14:32:10.123Z",
  "lines_added": 12,
  "lines_removed": 8,
  "change_id": "chg_1731075130"
}
```

---

## Environment Variables

| Variable | Description |
|---|---|
| `SMTP_HOST` | SMTP server hostname |
| `SMTP_USER` | SMTP username |
| `SMTP_PASS` | SMTP password |
| `FROM_EMAIL` | Sender email address |
| `PORT` | Server port (default: 8002) |

---

## Monetization Model

| Tier | Price | Targets | Interval | Features |
|---|---|---|---|---|
| **Free** | $0 | 3 | Hourly | Email alerts |
| **Starter** | $19/mo | 15 | 15 min | Email + webhooks, 30-day history |
| **Growth** | $49/mo | 50 | 5 min | All features, AI-powered change summaries |
| **Agency** | $129/mo | 200 | 1 min | Client reporting, API, white-label |

**Why it'll grow:** Every funded startup has a competitive intel process. Product managers, growth teams, and agencies all need this. Competitors like Visualping charge per-page; flat-fee model wins B2B deals.
