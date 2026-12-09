#!/usr/bin/env bash
# Cài DK Live OBS lên VPS Linux (Ubuntu 22.04/24.04, Debian 12) - AN TOÀN cho VPS đang chạy dịch vụ khác.
#
# Cài: desktop nhẹ XFCE + Remote Desktop (xrdp) + Google Chrome + Tailscale + tool (chạy từ mã nguồn).
# Chạy bằng root:   bash setup_vps.sh
#
# Cam kết KHÔNG ảnh hưởng dịch vụ đang chạy:
#   - Không apt upgrade; cấm needrestart tự khởi động lại dịch vụ (NEEDRESTART_MODE=l)
#   - Không sửa / xoá luật tường lửa có sẵn, chỉ THÊM luật cho cổng mạng Tailscale
#   - Không đổi DNS (hướng dẫn tailscale up --accept-dns=false)
#   - Chrome + tool chạy trong "lồng" giới hạn RAM/CPU (systemd scope) và bị ưu tiên tắt TRƯỚC
#     nếu máy thiếu RAM (oom_score_adj cao) -> PostgreSQL / web / bot không bị đụng tới
#   - Thêm swap 2GB nếu máy chưa có swap (chỉ dùng khi thiếu RAM)
#
# Sau khi chạy xong, BẠN TỰ LÀM:
#   1) passwd live                         -> mật khẩu đăng nhập Remote Desktop
#   2) tailscale up --accept-dns=false     -> mở link in ra, đăng nhập Tailscale
set -euo pipefail

APP_USER="live"
APP_DIR="/home/${APP_USER}/dk-live-obs"
REPO_URL="https://github.com/poseidon2k2/dk-live-obs-switcher.git"
CHROME_MEM="1800M"    # RAM tối đa cho Chrome
CHROME_CPU="120%"     # tối đa ~1.2 nhân CPU
TOOL_MEM="400M"

say() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m!! %s\033[0m\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "Cần chạy bằng root"; exit 1; }
command -v apt-get >/dev/null || { echo "Script này dành cho Ubuntu/Debian (apt)."; exit 1; }
export DEBIAN_FRONTEND=noninteractive
export NEEDRESTART_MODE=l NEEDRESTART_SUSPEND=1    # KHÔNG tự restart dịch vụ sau khi cài gói

say "0/8 Kiểm tra trước khi cài"
avail_mb=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
echo "RAM còn trống: ${avail_mb} MB"
if [ "${avail_mb}" -lt 1500 ] && [ "${FORCE:-0}" != "1" ]; then
  echo "RAM trống < 1500MB, dừng để không ảnh hưởng dịch vụ đang chạy. (Chạy lại với FORCE=1 nếu chắc chắn)"
  exit 1
fi
systemctl list-units --type=service --state=running --no-legend --plain | awk '{print $1}' > /root/dk-live-services-before.txt
echo "Đã lưu danh sách dịch vụ đang chạy: /root/dk-live-services-before.txt"

say "1/8 Cập nhật danh sách gói (không nâng cấp gói nào)"
apt-get update -y

say "2/8 Cài desktop XFCE + Remote Desktop (xrdp) + font tiếng Việt"
apt-get install -y --no-install-recommends \
  xfce4 xfce4-terminal xfce4-taskmanager dbus-x11 xorgxrdp xrdp \
  fonts-noto-core fonts-noto-color-emoji fonts-dejavu-core \
  python3-venv python3-tk git curl wget ca-certificates util-linux
adduser xrdp ssl-cert >/dev/null 2>&1 || true

say "3/8 Cài Google Chrome"
if ! command -v google-chrome >/dev/null; then
  wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
  apt-get install -y --no-install-recommends /tmp/chrome.deb
  rm -f /tmp/chrome.deb
fi

say "4/8 Cài Tailscale (KHÔNG đăng nhập, KHÔNG đổi DNS - bạn tự chạy tailscale up sau)"
if ! command -v tailscale >/dev/null; then
  curl -fsSL https://tailscale.com/install.sh | sh
fi
systemctl enable --now tailscaled

say "5/8 Swap 2GB (chỉ khi máy chưa có swap)"
if [ "$(swapon --show --noheadings | wc -l)" -eq 0 ]; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  sysctl -q vm.swappiness=10
  echo 'vm.swappiness=10' > /etc/sysctl.d/90-dk-live-swap.conf
  echo "Đã thêm swap 2GB (swappiness=10: chỉ dùng khi thật sự thiếu RAM)"
else
  echo "Đã có swap, bỏ qua"
fi

say "6/8 Tạo user '${APP_USER}' (Chrome không chạy bằng root)"
if ! id "${APP_USER}" >/dev/null 2>&1; then
  adduser --disabled-password --gecos "" "${APP_USER}"
fi
echo "xfce4-session" > "/home/${APP_USER}/.xsession"
chown "${APP_USER}:${APP_USER}" "/home/${APP_USER}/.xsession"
loginctl enable-linger "${APP_USER}" >/dev/null 2>&1 || true

say "7/8 Tải tool + cài thư viện Python + lối tắt có giới hạn RAM/CPU"
if [ -d "${APP_DIR}/.git" ]; then
  sudo -u "${APP_USER}" git -C "${APP_DIR}" pull --ff-only
else
  sudo -u "${APP_USER}" git clone "${REPO_URL}" "${APP_DIR}"
fi
sudo -u "${APP_USER}" python3 -m venv "${APP_DIR}/.venv"
sudo -u "${APP_USER}" "${APP_DIR}/.venv/bin/pip" install -q --upgrade pip
sudo -u "${APP_USER}" "${APP_DIR}/.venv/bin/pip" install -q -r "${APP_DIR}/requirements.txt"

# Chrome trong "lồng": tối đa ${CHROME_MEM} RAM, ${CHROME_CPU} CPU, bị tắt trước tiên nếu máy thiếu RAM
cat > /usr/local/bin/dk-chrome <<EOF
#!/bin/sh
exec systemd-run --user --scope --quiet -p MemoryMax=${CHROME_MEM} -p MemoryHigh=1500M -p CPUQuota=${CHROME_CPU} \\
  choom -n 900 -- /usr/bin/google-chrome --disable-gpu --disable-dev-shm-usage "\$@"
EOF
cat > /usr/local/bin/dk-live-obs <<EOF
#!/bin/sh
cd ${APP_DIR}
exec systemd-run --user --scope --quiet -p MemoryMax=${TOOL_MEM} -p CPUQuota=30% \\
  choom -n 800 -- ${APP_DIR}/.venv/bin/python ${APP_DIR}/main.py "\$@"
EOF
chmod 755 /usr/local/bin/dk-chrome /usr/local/bin/dk-live-obs

TOOL_ENTRY="[Desktop Entry]
Type=Application
Name=DK Live OBS
Comment=Tự đổi phông OBS theo sản phẩm ghim
Exec=/usr/local/bin/dk-live-obs
Icon=${APP_DIR}/extension/icon128.png
Terminal=false"
CHROME_ENTRY="[Desktop Entry]
Type=Application
Name=Chrome (DK Live - giới hạn RAM)
Comment=Mở Chrome cho Trình quản lý LIVE
Exec=/usr/local/bin/dk-chrome https://shop.tiktok.com/streamer/live/product/dashboard
Icon=google-chrome
Terminal=false"
H="/home/${APP_USER}"
sudo -u "${APP_USER}" mkdir -p "$H/Desktop" "$H/.config/autostart"
echo "${TOOL_ENTRY}"   | sudo -u "${APP_USER}" tee "$H/Desktop/dk-live-obs.desktop" "$H/.config/autostart/dk-live-obs.desktop" >/dev/null
echo "${CHROME_ENTRY}" | sudo -u "${APP_USER}" tee "$H/Desktop/dk-chrome.desktop" >/dev/null
chmod +x "$H/Desktop/"*.desktop

say "8/8 Tường lửa: chỉ THÊM luật cho Tailscale (luật cũ giữ nguyên) + bật xrdp"
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow in on tailscale0 comment 'dk-live: Remote Desktop qua Tailscale' >/dev/null
  echo "ufw: đã thêm 'allow in on tailscale0'. Cổng 3389 KHÔNG mở ra internet."
else
  warn "ufw không bật: cổng Remote Desktop 3389 có thể lộ ra internet. Nên bật tường lửa."
fi
systemctl enable xrdp
systemctl restart xrdp   # nạp lại quyền nhóm ssl-cert, nếu không xrdp không đọc được khoá TLS

say "Kiểm tra dịch vụ cũ vẫn chạy"
systemctl list-units --type=service --state=running --no-legend --plain | awk '{print $1}' > /tmp/dk-after.txt
missing=$(comm -23 <(sort /root/dk-live-services-before.txt) <(sort /tmp/dk-after.txt) || true)
if [ -n "${missing}" ]; then warn "Dịch vụ KHÔNG còn chạy sau khi cài:"; echo "${missing}"; else echo "OK: mọi dịch vụ chạy trước khi cài vẫn đang chạy."; fi

say "XONG phần tự động."
cat <<EOF

Còn 2 việc bạn tự làm trên VPS (qua SSH):
  1) passwd ${APP_USER}                    # mật khẩu đăng nhập Remote Desktop
  2) tailscale up --accept-dns=false      # mở link hiện ra để đăng nhập Tailscale (không đổi DNS của VPS)

Trên máy Windows: cài Tailscale (cùng tài khoản) -> Remote Desktop (mstsc) tới IP Tailscale của VPS,
user: ${APP_USER}. Trong desktop dùng biểu tượng "Chrome (DK Live - giới hạn RAM)" để mở Trình quản lý LIVE.
EOF
