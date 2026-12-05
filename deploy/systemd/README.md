# 🚀 Protein-Peptide Docking Platform — Deployment Guide

## 📋 Overview

This directory contains deployment configurations for the Protein-Peptide Docking Platform API server.

**Components**:
- `docking-api.service` — systemd service unit file
- `install.sh` — Automated installation script for Linux/systemd environments
- `README.md` — This file

---

## 🔧 Deployment Options

### Option 1: Local Development (Recommended for Testing)

```bash
# Terminal 1: Start API server
cd /path/to/protein-peptide-docking-task
export JWT_SECRET="your-dev-secret-here"
export GH_TOKEN="your-github-token"
python backend/api_server.py

# Terminal 2: Test health endpoint
curl http://localhost:5000/api/health
```

**Output**:
```json
{"status": "ok", "version": "1.0.0"}
```

---

### Option 2: systemd (Production on Linux Servers)

#### ✅ Prerequisites

- **OS**: Ubuntu 20.04+ or CentOS 7+
- **Python**: 3.11+ (with pip/uv)
- **User privilege**: `sudo` access
- **Network**: API will listen on `127.0.0.1:5000` (use reverse proxy for public access)

#### 📝 Step 1: Prepare the .env file

```bash
# From repository root
cp backend/.env.example backend/.env

# Edit with your secrets
nano backend/.env
```

**Required variables**:
```bash
JWT_SECRET=your-secret-key-at-least-32-chars
GH_TOKEN=your-github-api-token
CORS_ORIGINS=http://localhost:3000,https://your-domain.com
PORT=5000
HOST=127.0.0.1
```

#### 🚀 Step 2: Run Installation Script

```bash
cd /path/to/protein-peptide-docking-task

# Run as sudo
sudo bash deploy/systemd/install.sh
```

**What it does**:
1. Creates `docking-api` system user
2. Copies application to `/opt/docking-api`
3. Sets up data directories (jobs, results, logs)
4. Copies `.env` to `/etc/docking-api/.env` (restrictive permissions)
5. Installs systemd service file
6. Enables and starts the service

#### ✅ Verify Installation

```bash
# Check service status
sudo systemctl status docking-api

# Follow logs in real-time
sudo journalctl -u docking-api -f

# Test API
curl http://localhost:5000/api/health
```

#### 🛠️ Managing the Service

```bash
# Restart after updating code/config
sudo systemctl restart docking-api

# Stop (don't restart on reboot)
sudo systemctl stop docking-api

# Start
sudo systemctl start docking-api

# Disable auto-start (but keep running)
sudo systemctl disable docking-api

# View last 100 logs
sudo journalctl -u docking-api -n 100
```

#### 🔐 Reverse Proxy Setup (Recommended)

The API runs on `127.0.0.1:5000` only. For public access, use:

**Nginx Example**:
```nginx
server {
    listen 443 ssl http2;
    server_name api.your-domain.com;
    
    ssl_certificate /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;
    
    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

**Apache Example**:
```apache
<VirtualHost *:443>
    ServerName api.your-domain.com
    
    SSLEngine on
    SSLCertificateFile /path/to/cert.pem
    SSLCertificateKeyFile /path/to/key.pem
    
    ProxyPreserveHost On
    ProxyPass / http://127.0.0.1:5000/
    ProxyPassReverse / http://127.0.0.1:5000/
</VirtualHost>
```

---

### Option 3: Docker (Portable Containerization)

See `../docker/Dockerfile` for containerized deployment.

```bash
docker build -t docking-api:latest deploy/docker/
docker run -d \
  -e JWT_SECRET="your-secret" \
  -e GH_TOKEN="your-token" \
  -v /data/jobs:/app/jobs \
  -v /data/results:/app/results \
  -p 5000:5000 \
  docking-api:latest
```

---

## 📊 Service Architecture

```
┌─────────────────────────────────────┐
│   Frontend (GitHub Pages)           │  User submits jobs
│   index.html + app.js               │
└──────────────┬──────────────────────┘
               │ HTTPS / CORS
               ↓
┌─────────────────────────────────────┐
│   Reverse Proxy (Nginx/Apache)      │  SSL/TLS termination
│   api.your-domain.com               │
└──────────────┬──────────────────────┘
               │ HTTP (localhost only)
               ↓
┌─────────────────────────────────────┐
│   Flask API (port 5000)             │  Job API + auth
│   backend/api_server.py             │
│   systemd: docking-api.service      │
└──────────────┬──────────────────────┘
               │
        ┌──────┴──────┐
        ↓             ↓
   ┌────────────┐  ┌──────────┐
   │  Jobs DB   │  │ Pipeline │  Async job execution
   │  (JSON)    │  │ Runner   │
   └────────────┘  └──────────┘
                        ↓
                   ┌──────────────┐
                   │ Python DAG   │
                   │ LightDock    │
                   │ FlexPepDock  │
                   │ (subprocess) │
                   └──────────────┘
```

---

## 🔍 Troubleshooting

### Service won't start

```bash
# Check detailed error
sudo systemctl status docking-api -l

# View full error log
sudo journalctl -u docking-api -n 50 -p err
```

### "Permission denied" on data directories

```bash
# Fix permissions
sudo chown -R docking-api:docking-api /opt/docking-api/{jobs,results,logs,backend/data}
sudo chmod -R 755 /opt/docking-api/{jobs,results,logs,backend/data}
```

### ".env file not found"

```bash
# Ensure .env exists and is readable by docking-api user
sudo cat /etc/docking-api/.env  # Should show config
sudo -u docking-api cat /etc/docking-api/.env  # Should work
```

### API returns 500 errors

```bash
# Check application logs
sudo journalctl -u docking-api -f

# Try running manually to see errors
sudo -u docking-api python /opt/docking-api/backend/api_server.py
```

---

## 📋 Maintenance

### Updating the application

```bash
# Pull latest code
cd /path/to/protein-peptide-docking-task
git pull origin main

# Re-run installation
sudo bash deploy/systemd/install.sh

# Service will be restarted automatically
```

### Backup jobs and results

```bash
# Backup jobs database
sudo tar czf backup-jobs-$(date +%Y%m%d).tar.gz /opt/docking-api/jobs/

# Backup results
sudo tar czf backup-results-$(date +%Y%m%d).tar.gz /opt/docking-api/results/

# Backup configuration
sudo tar czf backup-config-$(date +%Y%m%d).tar.gz /etc/docking-api/
```

---

## 🔒 Security Checklist

- [ ] JWT_SECRET changed from default
- [ ] GH_TOKEN is a valid personal access token
- [ ] `.env` file has 640 permissions (not world-readable)
- [ ] API runs on localhost only (reverse proxy for public)
- [ ] HTTPS enabled on reverse proxy
- [ ] CORS_ORIGINS restricted to known domains
- [ ] Regular backups of jobs/results
- [ ] Log monitoring enabled (journalctl)
- [ ] Firewall configured (allow 443 to reverse proxy only)

---

## 📞 Support

For issues or questions, see:
- **Repository**: https://github.com/jong-liu/protein-peptide-docking-task
- **Issues**: https://github.com/jong-liu/protein-peptide-docking-task/issues
- **API Documentation**: See `backend/api_server.py` docstring
