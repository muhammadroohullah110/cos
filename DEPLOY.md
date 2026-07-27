# Deploying COS (Hostinger & elsewhere)

COS has two pieces:

1. **The engine** — Python + a real Chromium browser (Playwright). This is what
   actually scrapes Google Maps and enriches leads.
2. **The dashboard** — an installable PWA (the screen you use). It talks to the
   engine over the network.

**Important:** the engine **cannot run on Hostinger shared / cPanel web hosting.**
Shared hosting can't launch a browser process, which is exactly what scraping
needs. You have several realistic setups — pick one.

---

## Option R — Render (easiest cloud, recommended)

Render runs the whole thing from the included `Dockerfile` (which bundles
Chromium), gives you HTTPS + a domain automatically, and forwards WebSockets —
so it "just works" for the PWA.

1. Push this repo to GitHub.
2. In Render: **New → Blueprint**, select the repo. It reads `render.yaml`.
3. Deploy. Open the `https://…onrender.com` URL → **Install app**. Leave the
   **Engine URL** blank in Config (same origin).

Notes:
- **RAM:** Chromium needs ~500MB. The free tier (512MB) can work but is tight
  and sleeps after ~15 min idle (slow first request). The **Starter** plan is
  the reliable choice — `render.yaml` requests it.
- **Data:** `render.yaml` mounts a 1GB persistent disk at `/data` so your leads
  database survives deploys. Disks need a paid plan; on free tier, remove the
  `disk:` block and rely on Google Sheets export / CSV downloads (the database
  then resets on redeploy).
- **CSV:** exports download straight to your browser (the engine is remote), so
  you always get the file locally.

---

## Option A — Hostinger VPS (recommended for Hostinger)

Everything runs on one VPS. Cleanest and fully supported.

1. **Get a Hostinger VPS** (Ubuntu). Point a subdomain at it, e.g.
   `cos.yourdomain.com`, and enable SSL (Hostinger's panel or Let's Encrypt).

2. **SSH in and install:**
   ```bash
   sudo apt update && sudo apt install -y python3-venv python3-pip
   git clone <your repo> cos && cd cos
   python3 -m venv .venv
   ./.venv/bin/pip install -r requirements.txt
   ./.venv/bin/python -m playwright install --with-deps chromium
   ```
   `--with-deps` installs the system libraries Chromium needs on a server.

3. **Make it listen on the network.** Edit `config.yaml`:
   ```yaml
   dashboard:
     host: 0.0.0.0        # accept connections from outside
     port: 8321
     auto_open_browser: false
     allowed_origins: ["https://cos.yourdomain.com"]
   ```

4. **Put it behind HTTPS.** Run COS on `127.0.0.1:8321` and reverse-proxy it
   with Nginx + your SSL cert so the public URL is `https://cos.yourdomain.com`.
   The proxy must forward WebSockets (for live progress):
   ```nginx
   location / {
     proxy_pass http://127.0.0.1:8321;
     proxy_http_version 1.1;
     proxy_set_header Upgrade $http_upgrade;
     proxy_set_header Connection "upgrade";
     proxy_set_header Host $host;
   }
   ```
   (With Nginx doing SSL, set `host: 127.0.0.1` in step 3 and keep
   `allowed_origins` as your domain.)

5. **Run it as a service** so it survives reboots — a simple `systemd` unit
   running `./.venv/bin/python run_cos.py`.

6. Open `https://cos.yourdomain.com` on desktop or phone → **Install app** from
   the browser menu. Leave the **Engine URL** blank in Config (same server).

---

## Option B — PWA on Hostinger, engine on a VPS

Host just the dashboard on your Hostinger web hosting, engine on a VPS.

- Upload the contents of `cos/dashboard/static/` (plus `manifest.webmanifest`
  and `sw.js`) to your `public_html`. That serves the installable PWA.
- Run the engine on a VPS **with its own HTTPS URL** (Option A, steps 1–5).
- In the PWA → **Config → Connection → Engine URL**, enter the engine's URL,
  e.g. `https://cos-engine.yourdomain.com`.
- On the engine, set `allowed_origins` to your PWA's origin (the Hostinger
  domain) in `config.yaml`.

> ⚠️ **Both must be HTTPS.** A PWA served over HTTPS cannot talk to an engine
> over plain HTTP (browsers block "mixed content"). That's why the engine still
> needs a VPS with a domain and SSL. If you're going to stand up a VPS anyway,
> Option A is simpler.

---

## Option C — Local (your own computer)

No hosting at all. Great for solo use.

- Run `install.bat` / `./install.sh`, then `start.bat` / `./start.sh`.
- Open `http://localhost:8321` → **Install app**. It installs as a desktop/phone
  app that opens instantly and works offline for the interface.
- The engine runs on your machine while the app is open.

---

## Choosing an LLM (optional, all options)

Open **Config → AI provider** and pick any of: Anthropic (Claude), OpenAI,
Google Gemini, OpenRouter, Groq, DeepSeek, Mistral, a local **Ollama** (no key,
runs offline), or any custom OpenAI-compatible endpoint. Enter the model and
key, press **Test connection**. COS works fully without this.

## Quick checklist

- [ ] Engine reachable over **HTTPS** (Option A/B) — WebSockets forwarded
- [ ] `config.yaml` → `host: 0.0.0.0` (or `127.0.0.1` behind Nginx) and correct `allowed_origins`
- [ ] `playwright install --with-deps chromium` run on the server
- [ ] Opened the URL and used **Install app**
- [ ] (Split setup) Engine URL set in Config, and it's HTTPS
