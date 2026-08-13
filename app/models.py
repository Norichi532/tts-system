from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class Voice:
    code: str
    name: str


@dataclass(frozen=True)
class Language:
    code: str
    name: str
    voices: tuple[Voice, ...]


@dataclass(frozen=True)
class SynthesisResult:
    audio: np.ndarray
    sample_rate: int
    model_load_seconds: float
    first_audio_seconds: float
    synthesis_seconds: float


class TTSEngine(Protocol):
    name: str
    languages: tuple[Language, ...]

    def synthesize(self, text: str, language: str, voice: str) -> SynthesisResult:
        ...
