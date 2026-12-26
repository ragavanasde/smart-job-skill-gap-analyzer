# Railway Free Tier — Deployment Runbook

**Cost: $0/month — No credit card required anywhere**
**Storage: Railway Volume (persistent, 500 MB free)**
**DNS + TLS: Cloudflare free (email only, no card for DNS)**

---

## What You Need

| Account | URL | Credit Card? |
|---|---|---|
| Railway | railway.app | ❌ No — GitHub login |
| Cloudflare | cloudflare.com | ❌ No — email only (DNS only, NOT R2) |
| UptimeRobot | uptimerobot.com | ❌ No — email only |
| GitHub | Already have it | ❌ No |

---

## Architecture

```
User → Cloudflare DNS → Railway (FastAPI on port 8000)
                              ↓
                     Railway PostgreSQL (free)
                              ↓
                     Railway Volume /data/resumes (500 MB, persistent)

React → Railway Static Site (free, no sleep)
```

---

## STAGE 1 — Railway Account (you already have this)

✅ Done — you created it.

Go to https://railway.app → your dashboard is ready.

---

## STAGE 2 — Create Railway Project (10 minutes)

### 2.1 New project from GitHub
1. Railway Dashboard → **New Project**
2. **Deploy from GitHub repo**
3. Select `ragavanasde/smart-job-skill-gap-analyzer`
4. Railway detects `railway.toml` at root → uses your `Dockerfile`
5. Click **Deploy Now**

### 2.2 Add PostgreSQL
1. Inside the project → **+ New** → **Database** → **Add PostgreSQL**
2. Railway provisions free PostgreSQL automatically
3. Click the PostgreSQL service → **Variables** tab
4. Find `DATABASE_URL` — copy it, you need it in the next step

### 2.3 Add a Volume for resume storage
1. Click your backend service → **Settings** tab
2. Scroll to **Volumes** → **Add Volume**
3. Mount path: `/data/resumes`
4. Size: **1 GB** (Railway Free allows this)
5. Click Add

This volume persists across deploys — resume files survive restarts.

---

## STAGE 3 — Set Environment Variables (10 minutes)

Click backend service → **Variables** tab → add each one.

**Generate secret values first** — run these in your PowerShell window:

```powershell
# JWT_SECRET_KEY — copy the output
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"

# AUTH_ABUSE_HMAC_KEY — run again, different output
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"

# MFA_TOTP_KEYS — copy the JSON output
.\.venv\Scripts\python.exe -c "import secrets,json,base64; k=base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b'=').decode(); print(json.dumps({'1':k}))"
```

**Set these in Railway Variables tab:**

```
ENVIRONMENT                        = production
DATABASE_URL                       = <paste from PostgreSQL Variables tab>
JWT_SECRET_KEY                     = <generated above>
AUTH_SESSION_SECURITY_ENABLED      = true
AUTH_ABUSE_HMAC_KEY                = <generated above — different from JWT>
MFA_AUTHENTICATION_ENABLED         = true
MFA_TOTP_ACTIVE_KEY_VERSION        = 1
MFA_TOTP_KEYS                      = <generated above>
FRONTEND_URL                       = https://your-domain.com
BACKEND_URL                        = https://your-domain.com
CORS_ORIGINS                       = https://your-domain.com
TRUSTED_PROXY_IPS                  = 0.0.0.0/0
RESUME_STORAGE_BACKEND             = local
RESUME_LOCAL_STORAGE_ROOT          = /data/resumes
PAYMENT_PROVIDER                   = offline
RAZORPAY_TEST_MODE_ENABLED         = false
R14_AUTO_MIGRATE                   = true
PORT                               = 8000
LOG_LEVEL                          = INFO
```

**Never paste secret values into chat. Set them directly in Railway Variables.**

After saving variables → Railway automatically redeploys.

---

## STAGE 4 — Add Railway Secret for CI Auto-Deploy (5 minutes)

Railway CI deployment requires a token so GitHub Actions can trigger deploys.

### 4.1 Get Railway token
1. Railway → Account Settings (top right) → **Tokens**
2. **New Token** → Name: `github-actions-deploy`
3. Copy the token value

### 4.2 Add to GitHub repository secrets
1. GitHub → your repo → **Settings** → **Secrets and variables** → **Actions**
2. **New repository secret**
3. Name: `RAILWAY_TOKEN`
4. Value: paste the Railway token
5. Click **Add secret**

Now every push to main triggers automatic deployment after CI passes.

---

## STAGE 5 — Cloudflare DNS (10 minutes, no card)

### 5.1 Create Cloudflare account
1. Go to https://cloudflare.com → **Sign Up**
2. Email + password only — **no credit card**
3. Click **Add a Site** → enter your domain
4. Choose **Free plan**
5. Cloudflare gives you two nameservers like:
   `aria.ns.cloudflare.com` and `bob.ns.cloudflare.com`
6. Log into your domain registrar → update nameservers to Cloudflare's
7. Wait 5–30 minutes

### 5.2 Get Railway domain
1. Railway backend service → **Settings** → **Networking**
2. Click **Generate Domain** — you get a URL like
   `smart-job-skill-gap-analyzer-production.up.railway.app`

### 5.3 Add custom domain to Railway
1. Railway backend service → **Settings** → **Networking** → **Custom Domain**
2. Add: `api.your-domain.com`
3. Railway shows a CNAME value

### 5.4 Add DNS record in Cloudflare
1. Cloudflare Dashboard → your domain → **DNS** → **Add record**
2. Type: `CNAME`
3. Name: `api`
4. Target: the Railway CNAME value
5. Proxy: **Orange cloud ON** (Cloudflare handles TLS automatically)

### 5.5 Add frontend domain
Repeat for `your-domain.com` pointing to the frontend Railway service.

**TLS is automatic** — Cloudflare issues the certificate, no Certbot needed.

---

## STAGE 6 — Verify Deployment (5 minutes)

```
# Must return {"status":"ready"}
curl https://api.your-domain.com/ready

# Must return {"status":"ok"}
curl https://api.your-domain.com/health

# Open in browser — should show SJSG login page
https://your-domain.com
```

---

## STAGE 7 — Keep Free Tier Awake (5 minutes)

Railway Free services sleep after 5–10 minutes without traffic.

1. Go to https://uptimerobot.com → **Sign up** (email only, no card)
2. Dashboard → **+ Add New Monitor**
3. Type: **HTTP(s)**
4. URL: `https://api.your-domain.com/health`
5. Interval: **5 minutes**
6. Alert email: your email

This prevents sleep. The `/health` endpoint is lightweight — it never touches the database.

---

## STAGE 8 — Test the Full Flow (10 minutes)

1. Open `https://your-domain.com`
2. Register a new account
3. Upload a test PDF resume
4. Verify skill gap analysis appears
5. Railway Volume: backend service → **Settings** → Volumes → confirms file count

---

## Deployment on Every Push

After this setup, your deploy flow is:
```
git push origin main
  → GitHub Actions: quality job runs (~5 min)
  → GitHub Actions: security-scanners job runs (~3 min)
  → GitHub Actions: deploy job runs (~2 min)
  → Railway: builds Docker image (~3 min)
  → Railway: runs migrations automatically
  → Railway: zero-downtime swap
Total: ~13 minutes from push to live
```

---

## Free Tier Limits and Upgrade Triggers

| Limit | Free tier | Upgrade trigger |
|---|---|---|
| Compute | $5/month credit | When bill exceeds $5 → Railway Hobby $5/month |
| PostgreSQL | 500 MB | When DB > 400 MB → Railway Hobby |
| Volume storage | 500 MB | When resumes > 400 MB → upgrade volume |
| Sleep | Sleeps after inactivity | UptimeRobot prevents this |

**Typical small app usage:** ~$2–3/month compute, well within $5 credit.

---

## E4 Acceptance Checklist

- [ ] Railway project created with backend + PostgreSQL + Volume
- [ ] All environment variables set in Railway
- [ ] `RAILWAY_TOKEN` added to GitHub repository secrets
- [ ] `https://api.your-domain.com/ready` returns `{"status":"ready"}`
- [ ] 22 migrations applied (visible in Railway deploy logs)
- [ ] Frontend accessible at `https://your-domain.com`
- [ ] HTTPS working via Cloudflare (padlock in browser)
- [ ] UptimeRobot monitor active
- [ ] Test user registered and resume uploaded successfully
- [ ] Resume file persisted in Railway Volume (confirmed in dashboard)
