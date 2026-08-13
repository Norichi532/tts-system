from app.engines import KokoroEngine
from app.models import TTSEngine


def create_engines() -> dict[str, TTSEngine]:
    """Đăng ký engine mới tại đây để UI tự nhận model."""
    engines: list[TTSEngine] = [KokoroEngine()]
    return {engine.name: engine for engine in engines}
