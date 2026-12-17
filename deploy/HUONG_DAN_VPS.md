# Chạy DK Live OBS trên VPS Linux

Phần nặng nhất là tab Trình quản lý LIVE của TikTok Shop. Cách này đưa nó lên VPS, để máy live chỉ còn chạy OBS.

```
VPS Linux (Remote Desktop)                        Máy live Windows
Chrome + tiện ích DK Live OBS                     OBS (camera, phát live)
        │                                                ▲
        └──► DK Live OBS ──── Tailscale (mạng riêng) ────┘ cổng 4455
```

## 1. Cài trên VPS (chạy 1 lần, bằng root)

```bash
git clone https://github.com/poseidon2k2/dk-live-obs-switcher.git /root/dk-live-obs-src
bash /root/dk-live-obs-src/deploy/setup_vps.sh
```

Script tự cài các thứ sau:
- Desktop XFCE và Remote Desktop (xrdp)
- Google Chrome
- Tailscale
- Tool, chạy bằng user `live`

Script **không đụng** dịch vụ đang chạy trên VPS:
- Không nâng cấp gói nào.
- Giữ nguyên luật tường lửa cũ, chỉ thêm luật cho Tailscale. Remote Desktop **chỉ vào được qua Tailscale**.
- Chrome và tool chạy trong giới hạn RAM/CPU (Chrome tối đa 1.8 GB, tool 400 MB). Nếu máy thiếu RAM, hai cái này bị tắt trước.
- Thêm swap 2 GB nếu VPS chưa có.
- Cuối script tự kiểm tra: mọi dịch vụ chạy trước khi cài vẫn đang chạy.

Chạy xong, bạn **tự làm 2 việc** trên VPS:
```bash
passwd live      # đặt mật khẩu đăng nhập Remote Desktop
tailscale up --accept-dns=false   # mở link hiện ra, đăng nhập Tailscale (không đổi DNS của VPS)
```

## 2. Trên máy live (Windows có OBS)

1. Cài **Tailscale** (tailscale.com/download), đăng nhập **cùng tài khoản** với VPS.
2. Mở Tailscale, ghi lại **IP của máy live**. IP có dạng `100.x.x.x`.
3. OBS → **Công cụ → Cài đặt máy chủ WebSocket**: kiểm tra đã tick **Bật máy chủ WebSocket**, rồi ghi lại mật khẩu.
4. Nếu Windows Firewall hỏi có cho OBS kết nối mạng không, chọn **Cho phép**.

## 3. Vào VPS bằng Remote Desktop

1. Trên Windows, mở **Remote Desktop Connection** (gõ `mstsc` vào Start).
2. Computer: nhập **IP Tailscale của VPS** (`100.x.x.x`). User: `live`, mật khẩu là mật khẩu vừa đặt bằng `passwd live`.
3. Tool **DK Live OBS** tự mở khi đăng nhập. Nếu không thấy, có biểu tượng trên Desktop.
4. Mở Chrome bằng biểu tượng **Chrome (DK Live - giới hạn RAM)** trên Desktop, không mở Chrome theo cách khác.

## 4. Cài đặt trong tool (trên VPS)

1. Tab **Cài đặt**:
   - **Máy (host)**: nhập **IP Tailscale của máy live**. Không dùng `localhost`.
   - Nhập mật khẩu OBS, bấm **Lấy danh sách scene**, chọn scene, rồi bấm **Lưu**.
2. Bấm **Cài tiện ích Chrome** và làm theo hướng dẫn hiện ra. Thư mục tiện ích là `/home/live/dk-live-obs/chrome_extension`.
3. Mở Chrome trên VPS và đăng nhập **TikTok Shop**. Nên đăng nhập bằng **mã QR** quét từ app TikTok trên điện thoại.
4. Mở tab **Trình quản lý LIVE**. Có thể tắt công tắc **Video** ở khung xem trước cho nhẹ.
5. Trong tool, bấm **BẮT ĐẦU THEO DÕI**.

## 5. Khi đi live

- Muốn thoát Remote Desktop thì **đóng cửa sổ (bấm X)**, **không bấm Đăng xuất**. Chrome và tool vẫn chạy tiếp trên VPS.
- Tab Điều khiển của tool, dòng **Dò trang**, phải màu xanh và hiện *"…s trước"*.
- **Cập nhật nhanh** trên VPS sẽ tự `git pull` bản mới rồi mở lại tool. Tiện ích Chrome tự nạp theo.

## 6. Tự mở lại Chrome khi mất tín hiệu

- Đang theo dõi mà tiện ích im quá **60 giây**, tool tự tắt Chrome rồi mở lại trang Trình quản lý LIVE. Đăng nhập TikTok vẫn giữ.
- Sau mỗi lần mở lại, tool chờ 3 phút rồi mới xét tiếp. Mở lại 3 lần mà vẫn chưa ổn định thì tạm ngưng: vào VPS xem TikTok có bị đăng xuất không.
- Muốn tự tắt Chrome hoặc đóng tab TikTok thì bấm **Dừng** trong tool trước, nếu không tool sẽ mở lại.
- Đổi số giây hoặc tắt tính năng: tab **Cài đặt**, mục TikTok. Tính năng này chỉ có trên VPS, không có trên Windows.

## Lưu ý về TikTok

TikTok sẽ thấy tài khoản đăng nhập từ IP của VPS. Nên dùng VPS đặt **tại Việt Nam** và đăng nhập bằng mã QR. Nếu TikTok yêu cầu xác minh, làm theo hướng dẫn trên màn hình.
