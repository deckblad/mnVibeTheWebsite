#!/usr/bin/env bash
# One-time setup of a fresh Debian 12/13 VM as an mnVibe Docker host.
# Run as root on the new VM (or once on the Proxmox template VM):
#
#   curl -fsSL https://raw.githubusercontent.com/deckblad/mnVibeTheWebsite/main/scripts/bootstrap-vm.sh | bash
#   (or copy the file over and: sudo bash bootstrap-vm.sh)
#
# Installs Docker Engine + the Compose plugin from Docker's official apt
# repository, git, the QEMU guest agent, CIFS (NAS) mount support and
# automatic security updates.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root (sudo bash $0)" >&2
  exit 1
fi

apt-get update
apt-get install -y ca-certificates curl git rsync unattended-upgrades qemu-guest-agent cifs-utils
systemctl enable --now qemu-guest-agent || true

# Docker's apt repository (https://docs.docker.com/engine/install/debian/)
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# Security updates install themselves.
dpkg-reconfigure -f noninteractive unattended-upgrades

# Let the regular login user run docker without sudo.
if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != "root" ]; then
  usermod -aG docker "$SUDO_USER"
  echo "Added $SUDO_USER to the docker group (log out and back in to use it)."
fi

docker --version
docker compose version
echo "Docker host ready. Next: clone the repo into /srv/mnvibe (see docs/deployment.md)."
