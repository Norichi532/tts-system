# TTS Studio

Giao diện web cục bộ thử Kokoro TTS, phát âm thanh trên trình duyệt và hiển thị số liệu SLA.

## Chạy ứng dụng

```powershell
.\venv\Scripts\python.exe run.py
```

Trình duyệt sẽ tự mở tại `http://127.0.0.1:8765`.

Lần chạy đầu tiên của mỗi ngôn ngữ có thể chậm vì Kokoro cần tải và khởi tạo model.

## Thêm model mới

1. Tạo adapter trong `app/engines/` theo giao thức `TTSEngine` ở `app/models.py`.
2. Khai báo ngôn ngữ và giọng trong thuộc tính `languages`.
3. Đăng ký adapter tại `app/registry.py`; giao diện sẽ tự thêm model vào danh sách.
