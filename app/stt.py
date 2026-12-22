"""Speech-to-text using faster-whisper. Runs locally, no API key needed.

WHISPER_LANGUAGE sets the language for WhatsApp voice notes ("auto" lets Whisper
detect it). The dashboard keeps its own rule: "auto" is limited to Arabic or English.
"""
import base64
import os
import tempfile

from app.lang import pick_language

_models: dict[str, object] = {}


def _get_model(size: str | None = None):
    """One cached model per size, so WhatsApp voice notes can use 'small' while
    the dashboard uses a bigger one (DASHBOARD_WHISPER_SIZE=medium)."""
    size = size or os.getenv("WHISPER_MODEL_SIZE", "small")
    if size not in _models:
        try:
            from faster_whisper import WhisperModel
        except ImportError as err:
            raise RuntimeError(
                "Speech-to-text needs faster-whisper. Install it with: pip install -r requirements-ml.txt"
            ) from err
        _models[size] = WhisperModel(size, device="cpu", compute_type="int8")
    return _models[size]


def _transcribe(audio: bytes, language: str, model_size: str | None, vad: bool, restrict_auto: bool) -> str:
    # delete=False + close before use: Windows can't reopen a temp file
    # that is still open in this process. The suffix doesn't matter: ffmpeg
    # (via PyAV) detects the real format from the content, so webm/mp4/ogg all work.
    with tempfile.NamedTemporaryFile(suffix=".audio", delete=False) as f:
        f.write(audio)
        path = f.name

    try:
        model = _get_model(model_size)
        segments, info = model.transcribe(path, language=None if language == "auto" else language, vad_filter=vad)
        if restrict_auto and language == "auto":
            chosen = pick_language(info)
            if chosen != info.language:
                segments, info = model.transcribe(path, language=chosen, vad_filter=vad)
        return " ".join(seg.text.strip() for seg in segments).strip()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def transcribe_bytes(audio: bytes, language: str = "ar", model_size: str | None = None, vad: bool = False) -> str:
    """Dashboard transcription. "auto" is kept to Arabic or English."""
    return _transcribe(audio, language, model_size, vad, restrict_auto=True)


def transcribe_base64_audio(media_base64: str) -> str:
    """WhatsApp voice notes. With WHISPER_LANGUAGE=auto, Whisper decides the language."""
    language = os.getenv("WHISPER_LANGUAGE", "").strip() or "auto"
    return _transcribe(base64.b64decode(media_base64), language, None, False, restrict_auto=False)
