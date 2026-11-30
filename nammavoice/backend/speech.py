import io
import os
import re
import threading
import unicodedata
import wave
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

MODEL_ID = "facebook/mms-tts-tam"
MODEL_REVISION = "e9cf59dae34f0f51e3b1842876a658e4516f9fe4"
MODEL_DIRECTORY = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".cache"))) / "NammaVoice" / "models" / MODEL_REVISION
MODEL_FILES = ("config.json", "model.safetensors", "vocab.json", "tokenizer_config.json", "special_tokens_map.json")
MAX_CHUNK_CHARS = 180
MAX_CACHED_AUDIO_BYTES = 8 * 1024 * 1024
_lock = threading.Lock()
_cache_lock = threading.Lock()
_audio_cache: OrderedDict[str, bytes] = OrderedDict()
_cached_audio_bytes = 0

DIGITS = ("பூஜ்ஜியம்", "ஒன்று", "இரண்டு", "மூன்று", "நான்கு", "ஐந்து", "ஆறு", "ஏழு", "எட்டு", "ஒன்பது")
LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", (
    "ஏ", "பி", "சி", "டி", "ஈ", "எப்", "ஜி", "எச்", "ஐ", "ஜே", "கே", "எல்", "எம்",
    "என்", "ஓ", "பி", "க்யூ", "ஆர்", "எஸ்", "டி", "யூ", "வி", "டபிள்யூ", "எக்ஸ்", "ஒய்", "ஸெட்",
)))
WORDS = {
    "nammavoice": "நம்ம வாய்ஸ்", "voice": "வாய்ஸ்", "demo": "செயல்விளக்கம்",
    "one": "ஒன்று", "two": "இரண்டு", "three": "மூன்று", "four": "நான்கு", "five": "ஐந்து",
    "six": "ஆறு", "seven": "ஏழு", "eight": "எட்டு", "nine": "ஒன்பது", "ten": "பத்து",
    "oru": "ஒரு", "rendu": "இரண்டு", "moonu": "மூன்று", "naalu": "நான்கு",
    "day": "நாள்", "days": "நாட்கள்", "naal": "நாள்", "naala": "நாட்கள்",
    "week": "வாரம்", "weeks": "வாரங்கள்", "month": "மாதம்", "months": "மாதங்கள்",
    "hour": "மணி", "hours": "மணி", "today": "இன்று", "yesterday": "நேற்று",
}


class SpeechUnavailable(RuntimeError):
    pass


def prepare_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)

    def latin_word(match: re.Match[str]) -> str:
        word = match.group().lower()
        # Tamil MMS has no general English vocabulary; spell unknown words instead of dropping them.
        return " " + (WORDS[word] if word in WORDS else " ".join(LETTERS[letter] for letter in word)) + " "

    text = re.sub(r"[A-Za-z]+", latin_word, text)
    return re.sub(r"\d", lambda match: " " + DIGITS[int(match.group())] + " ", text)


def speech_chunks(text: str) -> list[str]:
    chunks: list[str] = []
    for sentence in re.split(r"[.!?;\n]+", prepare_text(text)):
        current = ""
        for word in sentence.split():
            if len(word) > MAX_CHUNK_CHARS:
                raise SpeechUnavailable("A word is too long for local speech. Add spaces and try again.")
            if current and len(current) + len(word) + 1 > MAX_CHUNK_CHARS:
                chunks.append(current)
                current = ""
            current = f"{current} {word}".strip()
        if current:
            chunks.append(current)
    if not chunks:
        raise SpeechUnavailable("Provide readable Tamil text for speech.")
    return chunks


class TamilSpeech:
    def __init__(self) -> None:
        if not all((MODEL_DIRECTORY / name).is_file() for name in MODEL_FILES):
            raise SpeechUnavailable("Local neural Tamil voice is not installed. Run setup_speech.py from the backend folder, then retry.")
        try:
            import torch
            from transformers import VitsModel, VitsTokenizer

            torch.set_num_threads(2)
            self.tokenizer = VitsTokenizer.from_pretrained(str(MODEL_DIRECTORY), local_files_only=True)
            self.model = VitsModel.from_pretrained(str(MODEL_DIRECTORY), local_files_only=True, use_safetensors=True)
            self.model.eval()
            self.model.requires_grad_(False)
            self.sample_rate = int(self.model.config.sampling_rate)
            self.vocabulary = self.tokenizer.get_vocab()
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            raise SpeechUnavailable("Cannot load the local neural Tamil voice. Check backend requirements and rerun setup_speech.py.") from error

    def synthesize(self, text: str) -> bytes:
        import numpy as np
        import torch

        chunks = speech_chunks(text)
        if any(char.isalpha() and char not in self.vocabulary for chunk in chunks for char in chunk):
            raise SpeechUnavailable("The local Tamil voice cannot pronounce some characters. Use Tamil script or English letters and digits.")
        output = io.BytesIO()
        try:
            with torch.inference_mode(), wave.open(output, "wb") as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(self.sample_rate)
                for index, chunk in enumerate(chunks):
                    inputs = self.tokenizer(chunk, return_tensors="pt")
                    waveform = self.model(**inputs).waveform[0].cpu().numpy()
                    if not waveform.size or not np.isfinite(waveform).all() or np.max(np.abs(waveform)) < 0.0001:
                        raise SpeechUnavailable("Local neural Tamil synthesis returned invalid or silent audio.")
                    if index:
                        audio.writeframes(b"\0\0" * int(self.sample_rate * 0.14))
                    audio.writeframes((np.clip(waveform, -1, 1) * 32767).astype("<i2").tobytes())
        except SpeechUnavailable:
            raise
        except (RuntimeError, OSError, ValueError) as error:
            raise SpeechUnavailable("Local neural Tamil synthesis failed. Try a shorter reply and restart the API if needed.") from error
        return output.getvalue()


@lru_cache(maxsize=1)
def engine() -> TamilSpeech:
    return TamilSpeech()


def _cached_audio(text: str) -> bytes | None:
    with _cache_lock:
        if text in _audio_cache:
            _audio_cache.move_to_end(text)
            return _audio_cache[text]
    return None


def synthesize_tamil(text: str) -> bytes:
    global _cached_audio_bytes
    cached = _cached_audio(text)
    if cached is not None:
        return cached
    # Serialize inference without making ready audio wait behind CPU work.
    with _lock:
        cached = _cached_audio(text)
        if cached is not None:
            return cached
        audio = engine().synthesize(text)
        with _cache_lock:
            if len(audio) <= MAX_CACHED_AUDIO_BYTES:
                while _audio_cache and _cached_audio_bytes + len(audio) > MAX_CACHED_AUDIO_BYTES:
                    _, removed = _audio_cache.popitem(last=False)
                    _cached_audio_bytes -= len(removed)
                _audio_cache[text] = audio
                _cached_audio_bytes += len(audio)
        return audio
