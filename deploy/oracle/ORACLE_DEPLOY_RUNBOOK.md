# Oracle Cloud Free Tier — Deployment Runbook

**Instance:** ARM Ampere A1 — 4 OCPU / 24 GB RAM / 200 GB boot (Always Free)
**Stack:** PostgreSQL 15 + FastAPI + React/Nginx + Certbot — all on one VM via Docker Compose
**Storage:** Oracle Object Storage S3-compatible API (Always Free: 20 GB)
**Cost:** $0

---

## STAGE 1 — Oracle Cloud Account and VM

### 1.1 Create Oracle Cloud account
1. Go to https://signup.cloud.oracle.com
2. Choose your home region (pick nearest — cannot change later)
   - India: **ap-mumbai-1** or **ap-hyderabad-1**
3. Complete identity verification (credit card required — not charged for Always Free)
4. Wait for account activation email (~15 min)

### 1.2 Create Always Free VM
1. OCI Console → Compute → Instances → **Create instance**
2. Name: `sjsg-prod`
3. Image: **Ubuntu 22.04** (Canonical)
4. Shape: Click **Change shape** → Ampere → `VM.Standard.A1.Flex`
   - OCPU: **4**, Memory: **24 GB** (Always Free limit)
5. Networking: Create new VCN or use existing; ensure public subnet
6. SSH keys: Upload your public key (`~/.ssh/id_rsa.pub`)
7. Boot volume: **200 GB** (Always Free limit)
8. Click **Create**

### 1.3 Open firewall ports
OCI Console → Networking → Virtual Cloud Networks → your VCN →
Security Lists → Default Security List → **Add Ingress Rules**:

| Source CIDR | Protocol | Port | Purpose |
|---|---|---|---|
| 0.0.0.0/0 | TCP | 80 | HTTP (Certbot ACME + redirect) |
| 0.0.0.0/0 | TCP | 443 | HTTPS |
| your-IP/32 | TCP | 22 | SSH (restrict to your IP) |

Also open the **OS firewall** on the VM itself:
```bash
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

---

## STAGE 2 — Domain and DNS

### 2.1 Point your domain to the VM
Get the VM's public IP from OCI Console → Compute → Instances.

At your DNS provider add:
```
A   your-domain.com        <vm-public-ip>
A   www.your-domain.com    <vm-public-ip>
```

Wait for DNS propagation (1–10 min with low TTL).
Verify: `nslookup your-domain.com`

---

## STAGE 3 — VM Setup

SSH into the VM:
```bash
ssh ubuntu@<vm-public-ip>
```

### 3.1 Install Docker + Compose
```bash
sudo apt-get update && sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
  | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
  https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo usermod -aG docker ubuntu
newgrp docker
docker --version  # should show 25+
```

### 3.2 Install AWS CLI (for Object Storage backups)
```bash
sudo apt-get install -y awscli
```

### 3.3 Clone the repository
```bash
sudo mkdir -p /opt/sjsg
sudo chown ubuntu:ubuntu /opt/sjsg
cd /opt/sjsg
git clone https://github.com/<your-username>/smart-job-skill-gap-analyzer.git .
```

---

## STAGE 4 — Oracle Object Storage (resume files + backups)

### 4.1 Create a bucket
OCI Console → Storage → Object Storage → **Create Bucket**
- Name: `sjsg-resumes`
- Visibility: **Private**
- Enable Object Versioning: **Yes**

### 4.2 Get the S3-compatible endpoint
OCI Console → Storage → Object Storage → Bucket Details.
The namespace is shown at the top.
Endpoint format:
```
https://<namespace>.compat.objectstorage.<region>.oraclecloud.com
```
Example: `https://axyz1234abc.compat.objectstorage.ap-mumbai-1.oraclecloud.com`

### 4.3 Create Customer Secret Keys (S3 credentials)
OCI Console → Profile (top right) → User Settings →
Resources → **Customer Secret Keys** → Generate Secret Key
- Name: `sjsg-prod`
- Save the **Access Key** and **Secret Key** immediately (secret shown once)

---

## STAGE 5 — Environment Configuration

On the VM:
```bash
cp /opt/sjsg/deploy/oracle/.env.oracle.example /opt/sjsg/deploy/oracle/.env.oracle
chmod 600 /opt/sjsg/deploy/oracle/.env.oracle
nano /opt/sjsg/deploy/oracle/.env.oracle
```

Fill every value. Key generation commands:
```bash
# JWT_SECRET_KEY
python3 -c "import secrets; print(secrets.token_urlsafe(64))"

# AUTH_ABUSE_HMAC_KEY (run again — must be different)
python3 -c "import secrets; print(secrets.token_urlsafe(64))"

# MFA_TOTP_KEYS
python3 -c "
import secrets, json, base64
k = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b'=').decode()
print(json.dumps({'1': k}))
"

# POSTGRES_PASSWORD
openssl rand -base64 32
```

Set `DATABASE_URL` using the generated `POSTGRES_PASSWORD`:
```
DATABASE_URL=postgresql+psycopg2://sjsg_app:<POSTGRES_PASSWORD>@postgres:5432/sjsg_prod
```

---

## STAGE 6 — Build and Initial TLS Certificate

### 6.1 Build images
```bash
cd /opt/sjsg
docker compose -f deploy/oracle/docker-compose.oracle.yml build
```

### 6.2 Start nginx on HTTP only first (Certbot needs port 80)
Temporarily edit `deploy/oracle/nginx/conf.d/sjsg.conf` — replace `${DOMAIN}`
with your actual domain (e.g., `your-domain.com`). Then:

```bash
docker compose -f deploy/oracle/docker-compose.oracle.yml up -d nginx certbot
```

### 6.3 Issue the TLS certificate
```bash
docker compose -f deploy/oracle/docker-compose.oracle.yml run --rm certbot \
  certbot certonly --webroot -w /var/www/certbot \
  -d your-domain.com -d www.your-domain.com \
  --email your-email@gmail.com \
  --agree-tos --non-interactive
```

Verify: `docker compose ... exec certbot ls /etc/letsencrypt/live/`

### 6.4 Start all services
```bash
source /opt/sjsg/deploy/oracle/.env.oracle
export $(cut -d= -f1 /opt/sjsg/deploy/oracle/.env.oracle | grep -v '^#')
docker compose -f deploy/oracle/docker-compose.oracle.yml up -d
```

---

## STAGE 7 — Verify Deployment

```bash
# Readiness check (must return {"status":"ready"})
curl -sf https://your-domain.com/ready | python3 -m json.tool

# TLS grade
curl -sI https://your-domain.com | grep -i "strict-transport"

# API health
curl -sf https://your-domain.com/health

# App logs
docker compose -f deploy/oracle/docker-compose.oracle.yml logs api --tail=50
```

Expected `/ready` response:
```json
{"status": "ready"}
```

---

## STAGE 8 — Backup Cron

```bash
# Make backup script executable
chmod +x /opt/sjsg/deploy/oracle/scripts/backup.sh

# Add daily backup at 02:00 UTC
(crontab -l 2>/dev/null; echo "0 2 * * * POSTGRES_USER=sjsg_app POSTGRES_DB=sjsg_prod RESUME_S3_BUCKET=sjsg-resumes RESUME_S3_ENDPOINT_URL=https://<namespace>.compat.objectstorage.<region>.oraclecloud.com AWS_ACCESS_KEY_ID=<OCI_S3_ACCESS_KEY> AWS_SECRET_ACCESS_KEY=<OCI_S3_SECRET_KEY> /opt/sjsg/deploy/oracle/scripts/backup.sh >> /var/log/sjsg-backup.log 2>&1") | crontab -

# Test the backup immediately
/opt/sjsg/deploy/oracle/scripts/backup.sh
```

---

## STAGE 9 — Deploy Updates

```bash
cd /opt/sjsg
git pull
docker compose -f deploy/oracle/docker-compose.oracle.yml build api frontend
docker compose -f deploy/oracle/docker-compose.oracle.yml up -d --no-deps api frontend
```

Zero-downtime: Compose replaces one container at a time. The `R14_AUTO_MIGRATE=true`
entrypoint runs `python -m scripts.deploy_bootstrap` before uvicorn starts —
migrations are idempotent and ledger-first.

---

## STAGE 10 — Restore from backup (disaster recovery)

```bash
# Download backup from Object Storage
aws s3 cp s3://sjsg-resumes/backups/sjsg-<date>.sql.gz /tmp/ \
  --endpoint-url https://<namespace>.compat.objectstorage.<region>.oraclecloud.com

# Restore (destructive — requires explicit confirmation)
/opt/sjsg/deploy/oracle/scripts/restore.sh \
  /tmp/sjsg-<date>.sql.gz \
  yes-destroy-data
```

---

## Always Free resource limits

| Resource | Limit | Used by |
|---|---|---|
| ARM Compute (A1) | 4 OCPU / 24 GB | VM running all containers |
| Boot volume | 200 GB | PostgreSQL data + images |
| Object Storage | 20 GB | Resumes + backups |
| Outbound data transfer | 10 TB/month | API + frontend traffic |
| Load Balancer | 1 (10 Mbps) | Optional — nginx handles TLS directly |

No load balancer needed for a single VM — nginx terminates TLS and proxies
to Docker containers on localhost.

---

## Completion checklist (E4 gate evidence)

- [ ] VM running, SSH accessible
- [ ] DNS pointing to VM IP
- [ ] `curl https://your-domain.com/ready` → `{"status":"ready"}`
- [ ] `Strict-Transport-Security` header present
- [ ] `Content-Security-Policy` header present
- [ ] Migration hashes verified on staging: `22/22`
- [ ] First backup completed and SHA-256 recorded
- [ ] Restore rehearsal completed successfully
- [ ] API logs show no errors after 10 minutes of operation
