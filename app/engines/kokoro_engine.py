from collections.abc import Iterator
from time import perf_counter

import re
import numpy as np
from kokoro import KPipeline


from app.models import Language, SynthesisResult, Voice

def split_text(text: str, max_words: int = 8, max_chars: int = 50) -> list[str]:
    """
    Chia văn bản thành các đoạn ngắn để giảm thời gian tạo audio đầu tiên.

    - Ưu tiên ngắt tại dấu câu.
    - Tiếng Anh: tối đa khoảng 8 từ mỗi đoạn.
    - Tiếng Nhật hoặc văn bản không có khoảng trắng: tối đa khoảng 50 ký tự mỗi đoạn.
    """
    text = text.strip()

    if not text:
        return []

    # Tách tại các dấu câu, đồng thời giữ lại dấu câu.
    sentence_parts = re.findall(
        r".+?(?:[,.;:!?，。；：！？、]+|$)",
        text,
    )

    chunks: list[str] = []

    for part in sentence_parts:
        part = part.strip()

        if not part:
            continue

        words = part.split()

        # Văn bản có khoảng trắng, ví dụ tiếng Anh.
        if len(words) > 1:
            for index in range(0, len(words), max_words):
                chunk = " ".join(words[index:index + max_words])
                if chunk:
                    chunks.append(chunk)

        # Tiếng Nhật hoặc văn bản không có khoảng trắng.
        else:
            for index in range(0, len(part), max_chars):
                chunk = part[index:index + max_chars].strip()
                if chunk:
                    chunks.append(chunk)

    return chunks

class KokoroEngine:
    """Kokoro adapter. Model được nạp lười và cache theo ngôn ngữ."""

    name = "Kokoro"
    sample_rate = 24_000
    languages = (
        Language("a", "Tiếng Anh (Mỹ)", (Voice("af_heart", "Heart - Nữ"), Voice("af_bella", "Bella - Nữ"), Voice("am_adam", "Adam - Nam"))),
        Language("b", "Tiếng Anh (Anh)", (Voice("bf_emma", "Emma - Nữ"), Voice("bm_george", "George - Nam"))),
        Language("j", "Tiếng Nhật", (Voice("jf_alpha", "Alpha - Nữ"), Voice("jf_gongitsune", "Gongitsune - Nữ"), Voice("jm_kumo", "Kumo - Nam"))),
    )

    def __init__(self) -> None:
        self._pipelines: dict[str, KPipeline] = {}

    def ensure_pipeline(self, language: str) -> float:
        """Nạp pipeline nếu cần và trả về thời gian nạp."""
        started = perf_counter()
        if language not in self._pipelines:
            self._pipelines[language] = KPipeline(lang_code=language)
        return perf_counter() - started

    def warm_up(
        self,
        language: str = "a",
        voice: str = "af_heart",
    ) -> float:
        """
        Nạp pipeline và chạy một inference ngắn.

        Trả về tổng thời gian warm-up.
        """
        started = perf_counter()

        # Duyệt hết generator để inference thực sự được thực hiện.
        for _ in self.synthesize_stream(
            text="Hello.",
            language=language,
            voice=voice,
        ):
            pass

        return perf_counter() - started
    def synthesize_stream(
        self,
        text: str,
        language: str,
        voice: str,
    ) -> Iterator[np.ndarray]:
        """Trả từng chunk audio ngay khi Kokoro xử lý xong."""
        self.ensure_pipeline(language)

        pipeline = self._pipelines[language]

        text_chunks = split_text(text)

        with __import__("torch").inference_mode():
            for text_chunk in text_chunks:
                generator = pipeline(
                    text_chunk,
                    voice=voice,
                    speed=1.0,
                )

                for _, _, audio in generator:
                    audio_chunk = np.asarray(audio, dtype=np.float32)

                    if audio_chunk.size > 0:
                        yield audio_chunk

    def synthesize(self, text: str, language: str, voice: str) -> SynthesisResult:
        started = perf_counter()
        load_started = perf_counter()
        if language not in self._pipelines:
            self._pipelines[language] = KPipeline(lang_code=language)
        load_seconds = perf_counter() - load_started

        chunks: list[np.ndarray] = []
        first_audio_seconds = 0.0
        for audio in self.synthesize_stream(
            text=text,
            language=language,
            voice=voice,
        ):
            if not chunks:
                first_audio_seconds = perf_counter() - started

            chunks.append(audio)

        if not chunks:
            raise RuntimeError("Model không tạo ra dữ liệu âm thanh.")
        return SynthesisResult(
            audio=np.concatenate(chunks),
            sample_rate=self.sample_rate,
            model_load_seconds=load_seconds,
            first_audio_seconds=first_audio_seconds,
            synthesis_seconds=perf_counter() - started,
        )
