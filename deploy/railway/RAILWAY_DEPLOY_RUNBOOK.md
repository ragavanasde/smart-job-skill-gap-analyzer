# Railway Free Tier — Deployment Runbook

**Cost: $0/month (no credit card required)**
**Stack: Railway Free (backend + PostgreSQL) + Cloudflare R2 (storage) + Cloudflare (DNS/TLS)**
**Sleep prevention: UptimeRobot free tier pings /health every 5 minutes**

---

## Architecture

```
User → Cloudflare CDN/DNS/TLS → Railway (FastAPI backend)
                                        ↓
                               Railway PostgreSQL
                                        ↓
                               Cloudflare R2 (resumes)
React frontend → Railway Static Site (or same service)
```

---

## STAGE 1 — Railway Account (5 minutes, no credit card)

1. Go to https://railway.app
2. Click **Login** → **Login with GitHub**
3. Authorize Railway to access your GitHub account
4. Railway automatically creates your free account

**Free plan gives you:**
- $5 of usage credits per month
- PostgreSQL included
- Static sites free forever
- Deploys from GitHub on every push

---

## STAGE 2 — Cloudflare Account (5 minutes, no credit card)

### 2.1 Sign up
1. Go to https://cloudflare.com
2. Click **Sign Up** — email and password only, no card

### 2.2 Add your domain
1. Dashboard → **Add a Site** → enter your domain
2. Cloudflare gives you two nameservers
3. Log into your domain registrar → update nameservers to Cloudflare's
4. Wait 5–30 minutes for propagation

### 2.3 Create Cloudflare R2 bucket (resume storage)
1. Cloudflare Dashboard → **R2 Object Storage** → **Create bucket**
2. Name: `sjsg-resumes`
3. Location: **Asia Pacific (APAC)** — closest to India
4. Click Create

### 2.4 Create R2 API credentials
1. R2 → **Manage R2 API Tokens** → **Create API Token**
2. Permissions: **Object Read & Write**
3. Scope: **Specific bucket** → `sjsg-resumes`
4. Click Create Token
5. **Save immediately** (shown once):
   - Access Key ID
   - Secret Access Key
   - Endpoint URL: `https://<account-id>.r2.cloudflarestorage.com`

---

## STAGE 3 — Deploy Backend to Railway (15 minutes)

### 3.1 Create a new Railway project
1. Railway Dashboard → **New Project**
2. Select **Deploy from GitHub repo**
3. Select `ragavanasde/smart-job-skill-gap-analyzer`
4. Railway detects the root `Dockerfile` via `railway.toml`

### 3.2 Add PostgreSQL database
1. Inside your Railway project → **+ New** → **Database** → **PostgreSQL**
2. Railway provisions a free PostgreSQL instance
3. Click the PostgreSQL service → **Variables** tab
4. Copy the `DATABASE_URL` value — you will use this next

### 3.3 Set backend environment variables
Click your backend service → **Variables** tab → Add each one:

**Required — generate these values (commands below):**
```
ENVIRONMENT                    = production
DATABASE_URL                   = <paste from Railway PostgreSQL Variables tab>
JWT_SECRET_KEY                 = <generate: see command below>
AUTH_ABUSE_HMAC_KEY            = <generate: see command below — different from JWT>
AUTH_SESSION_SECURITY_ENABLED  = true
MFA_AUTHENTICATION_ENABLED     = true
MFA_TOTP_ACTIVE_KEY_VERSION    = 1
MFA_TOTP_KEYS                  = <generate: see command below>
FRONTEND_URL                   = https://your-domain.com
BACKEND_URL                    = https://your-backend.up.railway.app
CORS_ORIGINS                   = https://your-domain.com
TRUSTED_PROXY_IPS              = 0.0.0.0/0
RESUME_STORAGE_BACKEND         = s3
RESUME_S3_ENDPOINT_URL         = https://<account-id>.r2.cloudflarestorage.com
RESUME_S3_REGION               = auto
RESUME_S3_BUCKET               = sjsg-resumes
RESUME_S3_PREFIX               = resumes
RESUME_S3_ADDRESSING_STYLE     = path
RESUME_S3_ENCRYPTION           = AES256
RESUME_S3_VERSIONING           = enabled
AWS_ACCESS_KEY_ID              = <R2 Access Key ID>
AWS_SECRET_ACCESS_KEY          = <R2 Secret Access Key>
PAYMENT_PROVIDER               = offline
RAZORPAY_TEST_MODE_ENABLED     = false
R14_AUTO_MIGRATE               = true
PORT                           = 8000
LOG_LEVEL                      = INFO
```

**Generate secret values on your machine (PowerShell):**
```powershell
# JWT_SECRET_KEY
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"

# AUTH_ABUSE_HMAC_KEY (run again — must be different output)
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"

# MFA_TOTP_KEYS
.\.venv\Scripts\python.exe -c "import secrets,json,base64; k=base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b'=').decode(); print(json.dumps({'1':k}))"
```

**Never paste secret values into chat. Set them directly in Railway Variables tab.**

### 3.4 Trigger first deploy
Railway auto-deploys when you push to GitHub. The deploy:
1. Builds your Docker image
2. Runs `backend-entrypoint` which calls `python -m scripts.deploy_bootstrap`
3. Applies all 22 migrations automatically (idempotent)
4. Starts uvicorn on port 8000

### 3.5 Verify backend
Railway gives you a URL like `https://smart-job-skill-gap-analyzer-production.up.railway.app`

```
curl https://your-railway-url.up.railway.app/ready
# Expected: {"status":"ready"}

curl https://your-railway-url.up.railway.app/health
# Expected: {"status":"ok"}
```

---

## STAGE 4 — Deploy Frontend to Railway (10 minutes)

### 4.1 Add frontend service to same project
1. Railway project → **+ New** → **GitHub Repo** → same repo
2. Railway will ask which directory — set **Root Directory** to `frontend`
3. It detects `frontend/railway.toml` and uses `frontend/Dockerfile`

### 4.2 Set frontend environment variables
```
VITE_API_URL = https://your-railway-backend-url.up.railway.app
```

### 4.3 Verify frontend
Railway gives a second URL for the frontend.
Open it in browser — you should see the SJSG login page.

---

## STAGE 5 — Custom Domain via Cloudflare (10 minutes)

### 5.1 Point domain to Railway backend
1. Railway backend service → **Settings** → **Domains** → **Add Custom Domain**
2. Enter: `api.your-domain.com`
3. Railway shows a CNAME target like `xxx.up.railway.app`
4. Cloudflare DNS → Add CNAME record:
   - Name: `api`
   - Target: `xxx.up.railway.app`
   - Proxy: **Orange cloud ON** (Cloudflare proxies traffic)

### 5.2 Point domain to Railway frontend
1. Railway frontend service → **Settings** → **Domains** → **Add Custom Domain**
2. Enter: `your-domain.com`
3. Railway shows a CNAME target
4. Cloudflare DNS → Add CNAME record:
   - Name: `@` (root domain)
   - Target: Railway CNAME
   - Proxy: **Orange cloud ON**

### 5.3 Update environment variables
Update in Railway Variables tab:
```
FRONTEND_URL  = https://your-domain.com
BACKEND_URL   = https://api.your-domain.com
CORS_ORIGINS  = https://your-domain.com
```
Redeploy both services after changing these.

---

## STAGE 6 — Keep Free Tier Awake (5 minutes)

Railway Free services sleep after 5–10 minutes of inactivity.

### 6.1 UptimeRobot (free, no credit card)
1. Go to https://uptimerobot.com → Sign up with email
2. Dashboard → **Add New Monitor**
3. Monitor Type: **HTTP(s)**
4. Friendly Name: `SJSG Backend`
5. URL: `https://api.your-domain.com/health`
6. Monitoring Interval: **5 minutes**
7. Click **Create Monitor**

This pings your backend every 5 minutes — prevents Railway from sleeping it.

---

## STAGE 7 — Verify Full Stack (10 minutes)

```
# Backend readiness (must return {"status":"ready"})
curl https://api.your-domain.com/ready

# TLS and security headers
curl -sI https://api.your-domain.com | grep -i strict-transport
curl -sI https://api.your-domain.com | grep -i x-content-type

# Frontend loads
# Open https://your-domain.com in browser
# Should show SJSG login page

# Register a test user
# Upload a test resume
# Verify it appears in R2 bucket (Cloudflare R2 dashboard)
```

---

## STAGE 8 — Auto-deploy on Push

Railway automatically redeploys when you push to GitHub main branch.

Deployment flow:
```
git push → GitHub Actions CI runs (quality + security-scanners)
         → Railway detects push → builds Docker image
         → runs migrations automatically (R14_AUTO_MIGRATE=true)
         → zero-downtime swap to new container
```

---

## Cost Summary

| Resource | Provider | Monthly Cost |
|---|---|---|
| Backend (FastAPI) | Railway Free | $0 ($5 credit covers it) |
| PostgreSQL | Railway Free | $0 (included in $5) |
| Frontend (React) | Railway Static | $0 |
| Resume storage | Cloudflare R2 | $0 (10 GB free) |
| DNS + TLS + CDN | Cloudflare | $0 |
| Sleep prevention | UptimeRobot | $0 |
| CI/CD | GitHub Actions | $0 |
| **Total** | | **$0/month** |
| Domain name | Any registrar | ~₹1,000/year |

---

## Upgrade Path (when you have paying users)

| Trigger | Action | Cost |
|---|---|---|
| Need always-on (no sleep risk) | Railway Hobby | $5/month |
| >10 GB resumes | R2 at $0.015/GB above free | ~$1–5/month |
| >500 MB PostgreSQL | Railway Hobby DB | Included in $5/month |

---

## E4 Acceptance Checklist

- [ ] Railway backend deployed and `/ready` returns `{"status":"ready"}`
- [ ] Railway PostgreSQL connected, 22 migrations applied
- [ ] Cloudflare R2 bucket created and credentials set
- [ ] Frontend deployed and loads in browser
- [ ] Custom domain pointing to Railway via Cloudflare
- [ ] HTTPS working (Cloudflare handles TLS automatically)
- [ ] UptimeRobot monitor active on `/health`
- [ ] Test user registered and resume uploaded successfully
- [ ] Resume file appears in R2 bucket
