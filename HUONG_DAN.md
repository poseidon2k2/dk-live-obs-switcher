# Hướng dẫn DK Live OBS

Tool tự bật phông nền OBS đúng với sản phẩm host đang ghim trên TikTok Shop LIVE.

```
Host ghim SP ──► Trình quản lý LIVE (shop.tiktok.com) hiện nút "Bỏ ghim" ở SP đó
             ──► Tool đọc tên SP, so từ khóa ──► OBS bật phông của SP đó, tắt các phông SP khác
```

Từ lúc host ghim đến lúc đổi phông mất khoảng 1–2 giây.

## 1. Cài lần đầu (trên máy Windows có OBS)

1. Tải `DKLiveOBS.exe` ở trang **Releases** của repo `poseidon2k2/dk-live-obs-switcher`.
2. Tạo 1 thư mục riêng, ví dụ `C:\DKLiveOBS\`, rồi bỏ file exe vào đó. Config, log và đăng nhập TikTok đều được lưu trong thư mục này.
3. Mở file exe. Nếu Windows hiện "Windows protected your PC", bấm **More info → Run anyway**. Cảnh báo này xuất hiện vì file chưa được ký số.
4. Máy cần có **Google Chrome** hoặc **Microsoft Edge**. Edge có sẵn trên Windows.

## 2. Bật WebSocket trong OBS

OBS → **Công cụ → WebSocket Server Settings** → tick **Enable WebSocket server** → bấm **Show Connect Info**.

## 3. Tab "Cài đặt"

- Điền **Mật khẩu** lấy từ Show Connect Info. Host để `localhost`, port để `4455`.
- Bấm **Lấy danh sách scene** và chọn scene đang live, ví dụ `CAM APP LAM DEP PHONG XANH`.
- Bấm **LƯU CÀI ĐẶT**. Ở tab Điều khiển, dòng OBS phải chuyển sang màu xanh.

## 4. Tab "Sản phẩm & phông nền"

- Bấm **Lấy nguồn từ OBS** để có danh sách phông.
- Với mỗi sản phẩm:
  - Nhập Tên.
  - Chọn **Nguồn OBS**, tức là phông nền của sản phẩm đó.
  - Nhập **Từ khóa**: một đoạn chữ có trong tên sản phẩm trên TikTok Shop. Không cần dấu. Nhiều từ khóa thì cách nhau bằng dấu phẩy.
  - Bấm **+ Thêm mới**. Muốn sửa thì chọn dòng, sửa, rồi bấm **Cập nhật dòng đang chọn**.
- Ô **Thử từ khóa**: dán tên sản phẩm trên TikTok vào để xem nó khớp với phông nào.
- Bấm **LƯU SẢN PHẨM**. Thay đổi có hiệu lực ngay, kể cả khi đang live.

Khi 2 sản phẩm có tên gần giống nhau, tool chọn từ khóa **dài hơn**. Ví dụ: `combo 2 tui cacao` thắng `cacao`.

## 5. Cài tiện ích Chrome (làm 1 lần)

Tool đọc sản phẩm đang ghim ngay trong **Chrome bạn đang dùng hằng ngày**, nơi đã đăng nhập TikTok Shop sẵn, thông qua một tiện ích nhỏ. Không cần đăng nhập lại.

1. Trong tool, ở tab **Điều khiển**, bấm **Cài tiện ích Chrome**. Thư mục `chrome_extension`, nằm cạnh file exe, sẽ mở ra. Đường dẫn tới thư mục đã được copy sẵn.
2. Mở Chrome, gõ `chrome://extensions` vào thanh địa chỉ rồi Enter.
3. Bật **Chế độ dành cho nhà phát triển** (Developer mode) ở góc trên bên phải.
4. Bấm **Tải tiện ích đã giải nén** (Load unpacked) và chọn thư mục `chrome_extension` ở trên. Có thể dán đường dẫn đã copy vào ô địa chỉ của hộp chọn thư mục.
5. Tiện ích **DK Live OBS** sẽ xuất hiện trong danh sách. Ghim nó lên thanh công cụ (biểu tượng 🧩 → 📌) để thấy trạng thái:
   - **ON** màu xanh: tiện ích đang gửi tín hiệu cho tool.
   - **OFF** màu xám: tool chưa mở, hoặc chưa bấm Bắt đầu theo dõi.
   - **!** màu đỏ: tiện ích đang được cài từ một thư mục khác. Hãy cài lại từ thư mục `chrome_extension` cạnh file exe.

**Không xóa hay di chuyển** thư mục `chrome_extension`. Mỗi khi tool cập nhật, tiện ích tự nạp bản mới, không cần cài lại.

> Muốn dùng cửa sổ Chrome riêng của tool thay cho tiện ích: vào tab **Cài đặt**, ở mục *Cách theo dõi* chọn **Cửa sổ Chrome riêng của tool**. Cách này phải đăng nhập TikTok Shop trong cửa sổ đó.

## 6. Khi đi live

1. Mở OBS, rồi mở DKLiveOBS. Dòng OBS phải màu xanh.
2. Trong Chrome thường của bạn, mở tab **Trình quản lý LIVE**: `https://shop.tiktok.com/streamer/live/product/dashboard`
3. Trong tool, bấm **▶ BẮT ĐẦU THEO DÕI**. Dòng **TikTok** sẽ chuyển thành **"Đang nhận từ tiện ích"** màu xanh.
4. Host ghim sản phẩm như bình thường, bằng điện thoại hay máy khác đều được. Tab Điều khiển hiển thị **Đang ghim** và **Phông đang bật**.
5. **Không đóng** tab Trình quản lý LIVE. Bạn vẫn dùng Chrome cho việc khác được, mở tab khác, thu nhỏ cửa sổ đều được.

Nếu tool lỗi, dùng các nút **Đổi phông bằng tay** để đổi thay.

## 7. Cập nhật

Khi có bản mới, góc trên bên phải sẽ hiện **"Có bản mới vX"**. Bấm **⟳ Cập nhật nhanh**. Tool sẽ tự tải bản mới, thay file và mở lại. Config và đăng nhập vẫn được giữ nguyên.

## 8. Khi có lỗi: gửi log để sửa

- Bấm **Tạo gói chẩn đoán**, *tốt nhất là lúc đang theo dõi và có sản phẩm đang ghim*.
- Tool tạo file `logs\chan_doan_....zip`. File này gồm:
  - log
  - config (mật khẩu đã được ẩn)
  - ảnh chụp trang TikTok
  - mã HTML của trang
  - kết quả dò nút "Bỏ ghim"
- Gửi file zip đó cho người sửa tool.
- Toàn bộ log nằm ở `logs\dklive.log`. Bấm **Mở thư mục log** để mở.

| Hiện tượng | Cách xử lý |
|---|---|
| OBS màu đỏ | OBS chưa mở, chưa bật WebSocket, hoặc sai mật khẩu |
| "Không thấy nguồn ..." | Vào tab Sản phẩm, chọn lại Nguồn OBS từ danh sách |
| TikTok: "Chờ tiện ích Chrome..." mãi không đổi | Chưa cài tiện ích, hoặc chưa mở tab Trình quản lý LIVE. Tải lại tab đó (F5) |
| Dò trang: `nut_bo_ghim=0` khi đang ghim | Chưa đăng nhập, hoặc trình duyệt không ở trang Trình quản lý LIVE. Nếu cả hai đều đúng mà vẫn vậy, gửi gói chẩn đoán |
| "KHÔNG khớp từ khóa nào" | Thêm từ khóa cho sản phẩm đó |
| Phông bị nháy | Tab Cài đặt → tăng "Chờ ổn định" lên 1500 |
