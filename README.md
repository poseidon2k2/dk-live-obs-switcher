# DK Live OBS

Tự đổi phông nền OBS theo sản phẩm đang ghim trên TikTok Shop LIVE.

- Tải bản mới nhất: [Releases](../../releases/latest) → `DKLiveOBS.exe`
- Hướng dẫn sử dụng: [HUONG_DAN.md](HUONG_DAN.md)

## Phát triển

```bash
pip install -r requirements.txt
python main.py             # mở giao diện
python main.py --selftest  # tự kiểm tra
```

Mỗi lần push lên `main`, GitHub Actions build `DKLiveOBS.exe`, chạy selftest và tạo release `v1.0.<n>`.
Máy đang dùng bấm **Cập nhật nhanh** để lên bản mới.
