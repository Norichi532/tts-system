import io
import json
import threading
import webbrowser
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import perf_counter

import soundfile as sf

from app.registry import create_engines


STATIC = Path(__file__).parent / "static" / "index.html"


class TTSApplication:
    def __init__(self, host: str = "127.0.0.1", port: int = 8765) -> None:
        self.host, self.port = host, port
        self.engines = create_engines()

    def warm_up(self) -> None:
        print("[TTS] Đang warm-up model...")

        engine = self.engines.get("Kokoro")

        if engine is None:
            print("[TTS] Không tìm thấy Kokoro để warm-up.")
            return

        try:
            elapsed = engine.warm_up(
                language="a",
                voice="af_heart",
            )

            print(
                f"[TTS] Warm-up Kokoro hoàn tất "
                f"trong {elapsed:.3f} giây."
            )
        except Exception as exc:
            # Warm-up lỗi không nên làm server dừng hoàn toàn.
            print(f"[TTS] Warm-up thất bại: {exc}")

    def run(self) -> None:
        self.warm_up()
        app = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def do_GET(self):
                if self.path == "/":
                    self._send(STATIC.read_bytes(), "text/html; charset=utf-8")
                elif self.path == "/api/config":
                    data = {name: [{"code": lang.code, "name": lang.name, "voices": [vars(v) for v in lang.voices]} for lang in engine.languages] for name, engine in app.engines.items()}
                    self._send(json.dumps(data, ensure_ascii=False).encode(), "application/json")
                else:
                    self.send_error(404)

            def do_POST(self):
                if self.path != "/api/synthesize":
                    self.send_error(404)
                    return

                try:
                    size = int(self.headers.get("Content-Length", "0"))
                    data = json.loads(self.rfile.read(size))

                    text = str(data["text"]).strip()
                    model_name = data["model"]
                    language = data["language"]
                    voice = data["voice"]

                    if not text:
                        raise ValueError("Vui lòng nhập nội dung cần đọc.")

                    engine = app.engines[model_name]

                    request_started = perf_counter()
                    model_load_seconds = engine.ensure_pipeline(language)

                    self.send_response(200)
                    self.send_header(
                        "Content-Type",
                        "application/x-ndjson; charset=utf-8",
                    )
                    self.send_header("Transfer-Encoding", "chunked")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()

                    inference_started = perf_counter()
                    server_first_chunk_seconds = 0.0
                    total_audio_seconds = 0.0
                    chunk_count = 0

                    for audio in engine.synthesize_stream(
                        text=text,
                        language=language,
                        voice=voice,
                    ):
                        if chunk_count == 0:
                            server_first_chunk_seconds = perf_counter() - request_started

                        audio_seconds = len(audio) / engine.sample_rate
                        total_audio_seconds += audio_seconds

                        wav_buffer = io.BytesIO()

                        sf.write(
                            wav_buffer,
                            audio,
                            engine.sample_rate,
                            format="WAV",
                            subtype="PCM_16",
                        )

                        encoded_audio = base64.b64encode(
                            wav_buffer.getvalue()
                        ).decode("ascii")

                        message = {
                            "type": "audio",
                            "index": chunk_count,
                            "duration": audio_seconds,
                            "data": encoded_audio,
                        }

                        message_bytes = (
                            json.dumps(message).encode("utf-8") + b"\n"
                        )

                        self._write_stream_chunk(message_bytes)
                        chunk_count += 1

                    synthesis_seconds = perf_counter() - inference_started
                    server_total_seconds = perf_counter() - request_started

                    if chunk_count == 0:
                        raise RuntimeError(
                            "Model không tạo ra dữ liệu âm thanh."
                        )

                    final_message = {
                        "type": "complete",
                        "metrics": {
                            "model_load": model_load_seconds,
                            "server_first_chunk": server_first_chunk_seconds,
                            "synthesis": synthesis_seconds,
                            "server_total": server_total_seconds,
                            "audio": total_audio_seconds,
                            "rtf": (
                                synthesis_seconds / total_audio_seconds
                                if total_audio_seconds > 0
                                else 0.0
                            ),
                        },
                    }

                    self._write_stream_chunk(
                        json.dumps(final_message).encode("utf-8") + b"\n"
                    )

                    # Kết thúc HTTP chunked response.
                    self.wfile.write(b"0\r\n\r\n")
                    self.wfile.flush()

                except BrokenPipeError:
                    print("[TTS] Trình duyệt đã ngắt kết nối.")

                except Exception as exc:
                    print(f"[TTS] Lỗi streaming: {exc}")

                    # Chỉ gửi response lỗi nếu header chưa được gửi.
                    if not self.wfile.closed:
                        try:
                            error_message = {
                                "type": "error",
                                "error": str(exc),
                            }

                            self._write_stream_chunk(
                                json.dumps(
                                    error_message,
                                    ensure_ascii=False,
                                ).encode("utf-8") + b"\n"
                            )

                            self.wfile.write(b"0\r\n\r\n")
                            self.wfile.flush()
                        except Exception:
                            pass

            def _send(self, body: bytes, content_type: str, headers=None, status=200):
                self.send_response(status); self.send_header("Content-Type", content_type); self.send_header("Content-Length", str(len(body)))
                for key, value in (headers or {}).items(): self.send_header(key, value)
                self.end_headers(); self.wfile.write(body)

            def log_message(self, format, *args):
                print(f"[TTS] {format % args}")
            def _write_stream_chunk(self, data: bytes) -> None:
                """
                Gửi một HTTP chunk đến trình duyệt ngay khi Kokoro tạo xong. Trình duyệt sẽ phát âm thanh ngay lập tức.
                """
                self.wfile.write(f"{len(data):X}\r\n".encode("ascii"))
                self.wfile.write(data)
                self.wfile.write(b"\r\n")
                self.wfile.flush()

        server = ThreadingHTTPServer((self.host, self.port), Handler)
        url = f"http://{self.host}:{self.port}"
        print(f"TTS Studio đang chạy tại {url} — nhấn Ctrl+C để dừng.")
        threading.Timer(0.7, lambda: webbrowser.open(url)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nĐã dừng TTS Studio.")
        finally:
            server.server_close()
