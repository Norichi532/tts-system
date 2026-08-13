# Nhật ký phát triển TTS Studio

## 1. Mục tiêu

Xây dựng ứng dụng thử nghiệm Text-to-Speech có:

- Ô nhập văn bản.
- Lựa chọn model, ngôn ngữ và giọng nói.
- Nút chạy thử và phát âm thanh trên trình duyệt.
- Hiển thị dữ liệu SLA để theo dõi hiệu năng.
- Kiến trúc dễ bổ sung model TTS mới.
- Tối ưu latency cảm nhận xuống dưới 1 giây nếu phần cứng cho phép.

## 2. Kiến trúc dự án

```text
TTS/
├── app/
│   ├── engines/
│   │   ├── __init__.py
│   │   └── kokoro_engine.py
│   ├── static/
│   │   └── index.html
│   ├── __init__.py
│   ├── main.py
│   ├── models.py
│   ├── registry.py
│   └── web.py
├── run.py
├── README.md
└── development.md
```

Vai trò của các thành phần:

- `run.py`: entry point dùng để khởi động ứng dụng.
- `app/main.py`: tạo và chạy ứng dụng web.
- `app/web.py`: HTTP server, API cấu hình và API streaming audio.
- `app/static/index.html`: giao diện và logic phát audio trên trình duyệt.
- `app/models.py`: các kiểu dữ liệu và giao thức chung cho TTS engine.
- `app/registry.py`: đăng ký các engine để giao diện tự nhận model.
- `app/engines/kokoro_engine.py`: adapter dành cho Kokoro.

## 3. Giao diện và SLA

Ứng dụng sử dụng giao diện web cục bộ tại:

```text
http://127.0.0.1:8765
```

Các chỉ số SLA:

- **Nạp model**: thời gian tạo pipeline/model khi chưa có trong cache.
- **Audio đầu tiên**: thời gian từ lúc gửi yêu cầu đến khi chunk đầu tiên sẵn sàng hoặc bắt đầu được phát.
- **Tổng tổng hợp**: thời gian tạo tất cả các chunk audio.
- **Độ dài audio**: tổng số giây âm thanh được tạo.
- **RTF**: tổng thời gian tổng hợp chia cho độ dài audio; càng thấp càng tốt.
- **Tổng request**: thời gian từ lúc trình duyệt gửi yêu cầu đến khi server gửi xong dữ liệu.

## 4. Các bước tối ưu latency đã thực hiện

### Bước 1: cho engine trả từng audio chunk

Đã thêm `synthesize_stream()` vào `KokoroEngine`.

Thay vì luôn ghép toàn bộ kết quả bằng `numpy.concatenate()`, method này dùng generator và `yield` từng chunk ngay khi Kokoro tạo xong. Phần tổng hợp không cần gradient được đặt trong `torch.inference_mode()`.

Method `synthesize()` cũ vẫn được giữ để hỗ trợ trường hợp cần nhận một mảng audio hoàn chỉnh. Method này sử dụng lại `synthesize_stream()` rồi ghép các chunk.

### Bước 2: chia văn bản thành đoạn ngắn

Đã thêm hàm `split_text()` trong `kokoro_engine.py`.

Quy tắc hiện tại:

- Ưu tiên ngắt tại dấu câu.
- Văn bản có khoảng trắng được chia tối đa khoảng 8 từ mỗi đoạn.
- Văn bản không có khoảng trắng, chẳng hạn tiếng Nhật, được chia theo số ký tự.

Mục đích là tạo đoạn đầu ngắn hơn để Kokoro trả audio đầu tiên sớm hơn, trong khi các đoạn sau tiếp tục được xử lý.

### Bước 3: stream audio qua HTTP

API `/api/synthesize` đã được chuyển sang response dạng:

```text
Content-Type: application/x-ndjson
Transfer-Encoding: chunked
```

Mỗi audio chunk được:

1. Chuyển thành WAV PCM 16-bit.
2. Mã hóa Base64.
3. Đóng gói thành một dòng JSON.
4. Gửi và flush ngay xuống trình duyệt.

Các loại message:

```json
{"type": "audio", "index": 0, "duration": 1.2, "data": "..."}
{"type": "complete", "metrics": {"first": 0.8, "rtf": 0.5}}
{"type": "error", "error": "Nội dung lỗi"}
```

Frontend đọc `response.body` bằng `ReadableStream`, giải mã từng WAV chunk bằng Web Audio API và xếp chúng nối tiếp nhau để phát.

## 5. Lỗi đã gặp và cách xử lý

### Python thiếu Tcl/Tk

Python có thể import `tkinter`, nhưng môi trường thiếu `init.tcl`, vì vậy giao diện desktop không thể khởi động. Giải pháp là chuyển sang giao diện web cục bộ dùng thư viện chuẩn `http.server`, không cần cài thêm framework UI.

### `IndentationError` trong `kokoro_engine.py`

Phần thân của `synthesize_stream()` chưa được thụt vào trong method; vòng lặp trong `synthesize()` cũng bị thụt sai. Đã căn chỉnh lại indentation và xác nhận bằng `compileall`.

### `name 'data' is not defined`

Method `_write_stream_chunk()` nhận tham số tên `chunk` nhưng phần thân sử dụng biến `data`. Đã đổi tên tham số thành `data` để thống nhất.

### Các cảnh báo không làm ứng dụng dừng

- Hugging Face cảnh báo request chưa có `HF_TOKEN`.
- PyTorch cảnh báo cấu hình dropout của LSTM.
- PyTorch cảnh báo `weight_norm` cũ sẽ bị deprecated.

Đây là warning từ dependency, không phải lỗi streaming hiện tại.

## 6. Chạy và kiểm tra

Khởi động ứng dụng:

```powershell
.\venv\Scripts\python.exe run.py
```

Kiểm tra cú pháp và import:

```powershell
.\venv\Scripts\python.exe -m compileall -q app run.py
```

Nếu đang chạy server, dùng `Ctrl+C` trước khi khởi động lại để mã nguồn mới được nạp.

Đoạn văn kiểm thử đề xuất:

```text
Hello, this is the first sentence. This is the second sentence. We are testing streaming text to speech performance.
```

Kết quả mong đợi:

- Chunk đầu được phát trong khi server vẫn tạo các chunk sau.
- Giao diện cập nhật latency phát âm thanh đầu tiên.
- Các chunk được xếp hàng và phát liên tục.
- Cuối request, giao diện hiển thị đầy đủ SLA.

## 7. Hướng phát triển tiếp theo

Để tiến gần mục tiêu latency dưới 1 giây:

1. Warm-up các pipeline và voice thường dùng khi server khởi động.
2. Kiểm tra CUDA và chạy inference trên GPU nếu có.
3. [x] Đo riêng thời gian tải model, thời gian server tạo chunk đầu và thời gian trình duyệt phát chunk đầu.
4. Điều chỉnh `max_words` và `max_chars` để cân bằng latency với độ tự nhiên.
5. Loại bỏ Base64 để giảm kích thước truyền tải, dùng binary streaming hoặc WebSocket khi cần.
6. Thêm hàng đợi và khóa inference nếu có nhiều request đồng thời.
7. Thử FP16/BF16, ONNX Runtime hoặc TensorRT trên phần cứng tương thích.
8. Ghi lịch sử SLA để so sánh giữa model, voice và cấu hình phần cứng.

Lưu ý: tổng thời gian tạo toàn bộ câu có thể lớn hơn 1 giây. Mục tiêu chính của streaming là đưa **thời gian người dùng nghe được âm thanh đầu tiên** xuống dưới 1 giây.
