# COS — Custom Outreach Scraper

COS finds businesses on Google Maps and pulls clean, contact-ready details —
name, phone, website, address, rating — and then visits each business's
website to collect the **emails, WhatsApp numbers, and social links** that
Google Maps never shows. It runs entirely on your own computer and delivers
leads as a CSV file or straight into a Google Sheet.

It runs as an **installable app (PWA)** on desktop and mobile, and its
dashboard is fully touch-friendly. Optional AI features work with **any**
major LLM — Claude, GPT, Gemini, Groq, DeepSeek, Mistral, OpenRouter, a local
Ollama, or any OpenAI-compatible endpoint.

It's built to keep working. Google changes its site constantly, so COS is
made of independent parts — like a machine you can service one piece at a
time. When one part needs a fix, you swap that part, not the whole tool.

---

## What you get per lead

| Field | From |
|---|---|
| Business name, category, address | Google Maps |
| Phone (raw + clean international format) | Google Maps |
| Website, rating, coordinates, Maps link | Google Maps |
| **Email(s)** | The business's website |
| **WhatsApp** | The business's website |
| **Facebook / Instagram / LinkedIn / X / YouTube / TikTok** | The business's website |
| **Lead score** (0–100) | Calculated — reachable, verified leads rank higher |

---

## Install (once)

You need **Python 3.10 or newer** (free from [python.org](https://www.python.org/downloads/) —
tick "Add Python to PATH" during setup).

- **Windows:** double-click `install.bat`
- **Mac / Linux:** run `./install.sh` in a terminal

The installer sets everything up in its own folder — it won't touch the rest
of your system.

## Run

- **Windows:** double-click `start.bat`
- **Mac / Linux:** run `./start.sh`

Your browser opens to the COS dashboard. Enter a business type and a city,
pick CSV or Google Sheet, and press **Begin acquisition**. Watch the grid
fill in, then collect your leads from the **Catalog** tab.

---

## Target exactly the leads you want

On the New Run screen, open **Advanced filters**:

- **No website only** — the businesses most likely to buy a website. (Also
  "Has website" or "Any".)
- **Rating range** — e.g. only 4.0+, or cap at 3.5 to find businesses that may
  need reputation help.
- **Review range** — few reviews often means a newer business.
- **Must have a phone**, and **must have an email** (kept only after enrichment
  finds one).

Filters that come from Maps data are applied *before* enrichment, so COS
doesn't waste time enriching businesses you don't want.

## Light or dark

Use the sun/moon button in the top bar to switch themes. Your choice is
remembered; by default COS follows your device's setting.

## How to get more results from one city

Google caps any single search at about 120 results. COS beats that by
mapping the city, searching it tile by tile, and automatically splitting any
tile that's too dense into smaller ones — so a busy city can return many
times more leads than a plain search would.

## Delivering to Google Sheets (optional)

CSV export needs no setup. For a live Google Sheet, open **Config → Google
Sheets** and follow the five on-screen steps (there's also a short guide in
the `credentials/` folder). It's a one-time, two-minute setup.

## Install as an app (PWA)

Open the dashboard in your browser and choose **Install app** (in the browser
menu, or the install icon in the address bar). COS installs as a real app on
your phone or computer — its own icon, full-screen, opens instantly, and the
interface works offline. It's mobile-first, so checking leads on your phone
feels native.

## AI features (optional)

COS works fully without AI. Open **Config → AI provider**, pick any provider,
enter a model and key, and press **Test connection**. Supported: **Anthropic
(Claude), OpenAI (GPT), Google Gemini, OpenRouter, Groq, DeepSeek, Mistral,
Ollama (local & free, no key), or any custom OpenAI-compatible endpoint.**
Three extras then switch on:

- **Selector Healer** — when Google changes its page layout, COS can propose
  a fix instead of breaking.
- **Query Expansion** — searches related terms automatically ("gym" also
  finds "fitness center", "CrossFit"…).
- **Smarter Lead Scoring** — ranks leads against a description of your offer.

Your key stays on your machine and is only ever sent to the provider you pick.

## Hosting

The dashboard PWA can be hosted anywhere (including Hostinger). The scraping
engine needs Python + a real browser, so it runs on a VPS or your own computer
— **not** on shared/cPanel hosting. Point the PWA at the engine via **Config →
Connection → Engine URL**. Full instructions with the three setups are in
[DEPLOY.md](DEPLOY.md).

---

## Using it responsibly

COS is a lead-research tool. Scraping Google Maps is against Google's Terms
of Service, and the contact details you collect are personal data. Use COS
only for legitimate outreach, respect unsubscribe requests and local
messaging/marketing laws (GDPR, CAN-SPAM, and your country's equivalents),
and don't send bulk unsolicited messages. You are responsible for how you
use the data COS collects.

## Where things live

| Folder | What's in it |
|---|---|
| `exports/` | Your CSV files |
| `data/` | The local database (your leads, run history) |
| `credentials/` | Your Google service-account file (if you use Sheets) |
| `config.yaml` | Settings (also editable from the Config screen) |

## For developers

- CLI: `python -m cos scrape "dentist" "Karachi, Pakistan" --max 200`
- Run tests: `python -m pytest`
- Architecture and module contracts: see `cos/core/contracts.py`. Every
  module talks only through those types, so any part can be replaced on its
  own. Fetchers live behind `cos/modules/fetcher/base.py`; DOM selectors are
  data in `cos/modules/extractor/selectors.yaml`.
