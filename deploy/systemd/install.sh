#!/bin/bash
# Protein-Peptide Docking Platform — systemd Installation Guide
# 
# Usage:
#   sudo bash deploy/systemd/install.sh
#
# This script:
# 1. Creates a dedicated system user (docking-api)
# 2. Sets up /opt/docking-api with proper permissions
# 3. Copies the systemd service file
# 4. Enables and starts the service

set -e

INSTALL_DIR="/opt/docking-api"
SERVICE_USER="docking-api"
SERVICE_GROUP="docking-api"
SERVICE_FILE="docking-api.service"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# Color output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${YELLOW}🔧 Installing Protein-Peptide Docking API...${NC}"

# Check if running as root
if [ "$EUID" -ne 0 ]; then 
  echo -e "${RED}❌ This script must be run as root (use: sudo bash ...)${NC}"
  exit 1
fi

# Step 1: Create system user
echo -e "${YELLOW}📝 Creating system user ${SERVICE_USER}...${NC}"
if id "${SERVICE_USER}" &>/dev/null; then
  echo "   User ${SERVICE_USER} already exists"
else
  useradd --system --no-create-home --shell /bin/false "${SERVICE_USER}"
  echo -e "${GREEN}   ✅ User created${NC}"
fi

# Step 2: Set up install directory
echo -e "${YELLOW}📁 Setting up ${INSTALL_DIR}...${NC}"
mkdir -p "${INSTALL_DIR}"
cp -r "${REPO_DIR}"/* "${INSTALL_DIR}/"
chown -R "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}"
chmod 755 "${INSTALL_DIR}"
echo -e "${GREEN}   ✅ Files copied${NC}"

# Step 3: Set up data directories
echo -e "${YELLOW}📂 Creating data directories...${NC}"
for dir in jobs results logs backend/data; do
  mkdir -p "${INSTALL_DIR}/${dir}"
  chown "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/${dir}"
  chmod 755 "${INSTALL_DIR}/${dir}"
done
echo -e "${GREEN}   ✅ Data directories created${NC}"

# Step 4: Copy .env
echo -e "${YELLOW}🔐 Setting up .env configuration...${NC}"
if [ -f "${REPO_DIR}/backend/.env" ]; then
  mkdir -p /etc/docking-api
  cp "${REPO_DIR}/backend/.env" /etc/docking-api/.env
  chown "${SERVICE_USER}:${SERVICE_GROUP}" /etc/docking-api/.env
  chmod 640 /etc/docking-api/.env
  echo -e "${GREEN}   ✅ .env copied to /etc/docking-api/.env${NC}"
else
  echo -e "${YELLOW}   ⚠️  ${REPO_DIR}/backend/.env not found${NC}"
  echo "   Creating from template..."
  mkdir -p /etc/docking-api
  cp "${REPO_DIR}/backend/.env.example" /etc/docking-api/.env
  chown "${SERVICE_USER}:${SERVICE_GROUP}" /etc/docking-api/.env
  chmod 640 /etc/docking-api/.env
  echo -e "${YELLOW}   ⚠️  Please edit /etc/docking-api/.env with your settings!${NC}"
fi

# Step 5: Install systemd service
echo -e "${YELLOW}⚙️  Installing systemd service...${NC}"
cp "${REPO_DIR}/deploy/systemd/${SERVICE_FILE}" /etc/systemd/system/
systemctl daemon-reload
echo -e "${GREEN}   ✅ Service file installed${NC}"

# Step 6: Enable and start
echo -e "${YELLOW}🚀 Enabling and starting service...${NC}"
systemctl enable "${SERVICE_FILE}"
systemctl start "${SERVICE_FILE}"
echo -e "${GREEN}   ✅ Service enabled and started${NC}"

# Step 7: Display status
echo
echo -e "${GREEN}✅ Installation complete!${NC}"
echo
echo "Useful commands:"
echo "  sudo systemctl status docking-api        # Check status"
echo "  sudo systemctl restart docking-api       # Restart"
echo "  sudo systemctl stop docking-api          # Stop"
echo "  sudo journalctl -u docking-api -f        # Follow logs"
echo
echo "Configuration:"
echo "  .env file: /etc/docking-api/.env"
echo "  Installation: ${INSTALL_DIR}"
echo
echo "API will be available at: http://localhost:5000/api/health"
