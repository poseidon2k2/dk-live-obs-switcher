#!/usr/bin/env bash
# Cài DK Live OBS lên VPS Linux (Ubuntu 22.04/24.04 hoặc Debian 12).
#
# Cài: desktop nhẹ XFCE + Remote Desktop (xrdp) + Google Chrome + Tailscale + tool (chạy từ mã nguồn).
# Chạy với quyền root:   bash setup_vps.sh
#
# Sau khi chạy xong, CẦN BẠN TỰ LÀM (script không làm thay):
#   1) passwd live          -> đặt mật khẩu cho user 'live' (dùng để đăng nhập Remote Desktop)
#   2) tailscale up         -> mở link in ra, đăng nhập Tailscale (cùng tài khoản với máy live OBS)
set -euo pipefail

APP_USER="live"
APP_DIR="/home/${APP_USER}/dk-live-obs"
REPO_URL="https://github.com/poseidon2k2/dk-live-obs-switcher.git"

say() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "Cần chạy bằng root"; exit 1; }
command -v apt-get >/dev/null || { echo "Script này dành cho Ubuntu/Debian (apt)."; exit 1; }
export DEBIAN_FRONTEND=noninteractive

say "1/7 Cập nhật danh sách gói"
apt-get update -y

say "2/7 Cài desktop XFCE + Remote Desktop (xrdp) + font tiếng Việt"
apt-get install -y --no-install-recommends \
  xfce4 xfce4-terminal xfce4-taskmanager dbus-x11 xorgxrdp xrdp \
  fonts-noto-core fonts-noto-color-emoji fonts-dejavu-core \
  python3 python3-venv python3-tk git curl wget ca-certificates ufw
adduser xrdp ssl-cert >/dev/null 2>&1 || true

say "3/7 Cài Google Chrome"
if ! command -v google-chrome >/dev/null; then
  wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
  apt-get install -y /tmp/chrome.deb
  rm -f /tmp/chrome.deb
fi

say "4/7 Cài Tailscale (mạng riêng nối VPS <-> máy live OBS)"
if ! command -v tailscale >/dev/null; then
  curl -fsSL https://tailscale.com/install.sh | sh
fi
systemctl enable --now tailscaled

say "5/7 Tạo user '${APP_USER}' (Chrome không chạy bằng root)"
if ! id "${APP_USER}" >/dev/null 2>&1; then
  adduser --disabled-password --gecos "" "${APP_USER}"
fi
echo "xfce4-session" > "/home/${APP_USER}/.xsession"
chown "${APP_USER}:${APP_USER}" "/home/${APP_USER}/.xsession"

say "6/7 Tải tool + cài thư viện Python"
if [ -d "${APP_DIR}/.git" ]; then
  sudo -u "${APP_USER}" git -C "${APP_DIR}" pull --ff-only
else
  sudo -u "${APP_USER}" git clone "${REPO_URL}" "${APP_DIR}"
fi
sudo -u "${APP_USER}" python3 -m venv "${APP_DIR}/.venv"
sudo -u "${APP_USER}" "${APP_DIR}/.venv/bin/pip" install -q --upgrade pip
sudo -u "${APP_USER}" "${APP_DIR}/.venv/bin/pip" install -q -r "${APP_DIR}/requirements.txt"

# Biểu tượng trên desktop + tự mở tool khi đăng nhập Remote Desktop
LAUNCHER="[Desktop Entry]
Type=Application
Name=DK Live OBS
Comment=Tự đổi phông OBS theo sản phẩm ghim
Exec=${APP_DIR}/.venv/bin/python ${APP_DIR}/main.py
Path=${APP_DIR}
Icon=${APP_DIR}/extension/icon128.png
Terminal=false"
sudo -u "${APP_USER}" mkdir -p "/home/${APP_USER}/Desktop" "/home/${APP_USER}/.config/autostart"
echo "${LAUNCHER}" | sudo -u "${APP_USER}" tee "/home/${APP_USER}/Desktop/dk-live-obs.desktop" >/dev/null
echo "${LAUNCHER}" | sudo -u "${APP_USER}" tee "/home/${APP_USER}/.config/autostart/dk-live-obs.desktop" >/dev/null
chmod +x "/home/${APP_USER}/Desktop/dk-live-obs.desktop"

say "7/7 Tường lửa: SSH mở, Remote Desktop CHỈ qua Tailscale"
ufw allow 22/tcp >/dev/null
ufw allow in on tailscale0 >/dev/null
ufw --force enable >/dev/null
systemctl enable --now xrdp
systemctl restart xrdp

say "XONG phần tự động."
cat <<EOF

Còn 2 việc bạn tự làm trên VPS (qua SSH):
  1) passwd ${APP_USER}     # đặt mật khẩu đăng nhập Remote Desktop
  2) tailscale up          # mở link hiện ra để đăng nhập Tailscale

Sau đó trên máy Windows:
  - Cài Tailscale, đăng nhập cùng tài khoản
  - Mở "Remote Desktop Connection" (mstsc), nhập IP Tailscale của VPS: $(tailscale ip -4 2>/dev/null || echo '100.x.x.x (sau khi tailscale up)')
  - Đăng nhập user: ${APP_USER}
EOF
