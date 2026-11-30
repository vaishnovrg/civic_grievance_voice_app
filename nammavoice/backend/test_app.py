import io
import re
import struct
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor
from collections import OrderedDict
from threading import Event
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import create_app
from speech import MAX_CHUNK_CHARS, SpeechUnavailable, TamilSpeech, prepare_text, speech_chunks, synthesize_tamil
from workflow import QUESTIONS, WELCOME, matching_categories, parse_duration

@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path / 'test.db'}", prewarm_speech=False)) as connection:
        yield connection


def new_session(client):
    response = client.post("/api/sessions")
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}


def say(client, headers, text, request_id=None):
    response = client.post("/api/chat", headers=headers, json={
        "text": text, "request_id": request_id or str(uuid.uuid4()),
    })
    assert response.status_code == 200, response.text
    return response.json()


def prepare(client, headers, street="First Main Road"):
    for text, expected in [
        ("Enga area-la moonu naala thanni varala", "locality"),
        ("Adyar", "street"),
        (street, "landmark"),
        ("Public library", "urgency"),
        ("normal", "review"),
    ]:
        response = say(client, headers, text)
        assert response["state"]["stage"] == expected
    return response


def test_configured_data_directory_persists_database(tmp_path, monkeypatch):
    monkeypatch.setenv("NAMMAVOICE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with TestClient(create_app(prewarm_speech=False)) as first:
        headers = new_session(first)
    with TestClient(create_app(prewarm_speech=False)) as restarted:
        assert restarted.get("/api/session", headers=headers).status_code == 200
    assert (tmp_path / "nammavoice.db").is_file()
    assert not (tmp_path / ".staff-key").exists()


@pytest.mark.parametrize(("text", "expected"), [
    ("தண்ணி வரல", ["water"]),
    ("Water supply illa", ["water"]),
    ("சாக்கடை அடைஞ்சிருக்கு", ["sewage"]),
    ("Street light work aagala", ["streetlight"]),
    ("குப்பை தேங்கி இருக்கிறது", ["garbage"]),
    ("road damage", ["road"]),
    ("broad", []),
    ("water and garbage", ["water", "garbage"]),
])
def test_category_rules(text, expected):
    assert matching_categories(text) == expected


def test_duration_extracts_only_duration():
    assert parse_duration("Enga area-la moonu naala thanni varala") == "moonu naala"
    assert parse_duration("3 days no water") == "3 days"
    assert parse_duration("மூன்று நாட்கள் தண்ணீர் இல்லை") == "மூன்று நாட்கள்"
    assert parse_duration("some time") is None


def test_confirmation_tracking_staff_and_restart_persistence(client, tmp_path):
    headers = new_session(client)
    review = prepare(client, headers)
    assert review["registration"] is None
    assert client.get("/api/complaints", headers=headers).json() == []
    assert say(client, headers, "yes but change the street")["state"]["stage"] == "review"
    result = say(client, headers, "ஆம்.")
    registration = result["registration"]
    assert result["state"]["stage"] == "complete"
    own = client.get("/api/complaints", headers=headers).json()
    assert len(own) == 1
    reference = registration["reference"]
    assert say(client, headers, "status")["reply"].startswith(reference)
    assert client.post("/api/track", json=registration).status_code == 200
    assert client.post("/api/track", json={**registration, "access_code": "wrong"}).status_code == 404
    other = new_session(client)
    assert client.get("/api/complaints", headers=other).json() == []
    assert "கிடைக்கவில்லை" in say(client, other, reference)["reply"]
    assert [item["reference"] for item in client.get("/api/staff/complaints").json()] == [reference]
    patch = {"status": "in_progress", "assignee": "Demo staff", "note": "Inspection scheduled."}
    assert client.patch(f"/api/staff/complaints/{reference}", json=patch).status_code == 200
    patch = {**patch, "status": "resolved", "note": "Water restored in demo."}
    assert client.patch(f"/api/staff/complaints/{reference}", json=patch).status_code == 200
    assert client.post("/api/track", json=registration).json()["status"] == "resolved"
    with TestClient(create_app(f"sqlite:///{tmp_path / 'test.db'}", prewarm_speech=False)) as restarted:
        assert restarted.get("/api/session", headers=headers).json()["state"]["stage"] == "complete"
        assert restarted.post("/api/track", json=registration).json()["status"] == "resolved"


def test_retries_and_concurrent_confirmations_register_once(client):
    headers = new_session(client)
    prepare(client, headers)
    request_id = str(uuid.uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: say(client, headers, "ஆம்", request_id), range(2)))
    assert results[0]["registration"] == results[1]["registration"]
    assert len(client.get("/api/complaints", headers=headers).json()) == 1
    say(client, headers, "ஆம்")
    assert len(client.get("/api/complaints", headers=headers).json()) == 1


@pytest.mark.parametrize("registered", [False, True])
def test_fresh_conversation_clears_history_and_draft_but_keeps_complaints(client, registered):
    headers = new_session(client)
    welcome = client.get("/api/session", headers=headers).json()
    prepare(client, headers)
    registration = say(client, headers, "ஆம்")["registration"] if registered else None
    complaints = client.get("/api/complaints", headers=headers).json()

    for _ in range(2):
        response = client.post("/api/reset", headers=headers)
        assert response.status_code == 200
        assert response.json() == welcome
        assert client.get("/api/session", headers=headers).json() == welcome
        assert client.get("/api/complaints", headers=headers).json() == complaints

    if registration:
        assert client.post("/api/track", json=registration).status_code == 200
    fresh = say(client, headers, "garbage")
    assert fresh["state"]["stage"] == "locality"
    assert fresh["state"]["draft"] == {"category": "garbage"}
    assert len(fresh["history"]) == 3


def test_duplicate_warning_does_not_leak_reference_or_autoregister(client):
    first = new_session(client)
    prepare(client, first)
    registration = say(client, first, "ஆம்")["registration"]
    second = new_session(client)
    response = prepare(client, second, street="  FIRST   MAIN ROAD ")
    assert len(response["duplicates"]) == 1
    assert registration["reference"] not in response["reply"]
    assert client.get("/api/complaints", headers=second).json() == []
    say(client, second, "இல்லை")
    assert client.get("/api/complaints", headers=second).json() == []


def test_uncertainty_location_repetition_and_cancel(client):
    headers = new_session(client)
    assert say(client, headers, "???")["state"]["stage"] == "category"
    assert say(client, headers, "water and garbage")["state"]["stage"] == "category"
    assert say(client, headers, "water")["state"]["stage"] == "locality"
    assert say(client, headers, "water")["state"]["stage"] == "locality"
    assert say(client, headers, "Tambaram")["state"]["stage"] == "locality"
    assert say(client, headers, "Unknown village")["state"]["stage"] == "locality"
    assert say(client, headers, "அடையாறு")["state"]["stage"] == "street"
    assert say(client, headers, "அடையாறு")["state"]["stage"] == "street"
    assert say(client, headers, "cancel")["state"]["draft"] == {}
    assert client.get("/api/complaints", headers=headers).json() == []


def test_invalid_duration_and_urgency_require_clarification(client):
    headers = new_session(client)
    for text in ("road", "anna-nagar", "School Street", "School"):
        response = say(client, headers, text)
    assert response["state"]["stage"] == "duration"
    assert say(client, headers, "a while")["state"]["stage"] == "duration"
    assert say(client, headers, "3 days")["state"]["stage"] == "urgency"
    assert say(client, headers, "maybe")["state"]["stage"] == "urgency"
    assert say(client, headers, "urgent")["state"]["stage"] == "review"


def test_staff_transition_and_citizen_auth_validation(client):
    assert client.get("/api/session").status_code == 401
    assert client.post("/api/reset").status_code == 401
    headers = new_session(client)
    prepare(client, headers)
    reference = say(client, headers, "ஆம்")["registration"]["reference"]
    path = f"/api/staff/complaints/{reference}"
    body = {"status": "resolved", "note": "Not yet in progress"}
    assert client.patch(path, json=body).status_code == 409
    assert client.patch(path, json={**body, "status": "invalid"}).status_code == 422
    assert client.patch(path, json={**body, "status": "assigned"}).status_code == 422


def test_local_tamil_speech_returns_non_silent_wav_without_network(client, monkeypatch):
    def forbidden_request(*_args, **_kwargs):
        pytest.fail("Neural speech attempted an outbound HTTP request.")

    monkeypatch.setattr("requests.sessions.Session.request", forbidden_request)
    headers = new_session(client)
    response = client.post("/api/speech", headers=headers, json={"text": "வணக்கம்! உங்கள் புகாரைப் பதிவு செய்யலாமா?"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-speech-model"] == "facebook/mms-tts-tam"
    with wave.open(io.BytesIO(response.content), "rb") as audio:
        assert audio.getnchannels() == 1
        assert audio.getsampwidth() == 2
        assert audio.getframerate() == 16000
        assert audio.getnframes() / audio.getframerate() > 1
        pcm = audio.readframes(audio.getnframes())
    samples = struct.iter_unpack("<h", pcm)
    assert max(abs(value[0]) for value in samples) > 500


def test_neural_speech_keeps_identifiers_and_mixed_text_pronounceable():
    prepared = " ".join(prepare_text("NammaVoice: NV-2089-AF, ௧௨; moonu naala.").split())
    assert not re.search(r"[A-Za-z0-9\u0be6-\u0bef]", prepared)
    assert "நம்ம வாய்ஸ்" in prepared
    assert "என் வி" in prepared
    assert "இரண்டு பூஜ்ஜியம் எட்டு ஒன்பது" in prepared
    assert "ஏ எப்" in prepared
    assert "ஒன்று இரண்டு" in prepared
    assert "மூன்று நாட்கள்" in prepared


def test_neural_speech_bounds_chunks_without_losing_tamil_words():
    text = "உங்கள் பகுதியில் குடிநீர் பிரச்சினை இருப்பதாகப் புரிந்துகொண்டேன். " * 12
    chunks = speech_chunks(text)
    assert len(chunks) > 1
    assert all(len(chunk) <= MAX_CHUNK_CHARS for chunk in chunks)
    assert " ".join(chunks).split() == text.replace(".", "").split()
    with pytest.raises(SpeechUnavailable, match="too long"):
        speech_chunks("அ" * (MAX_CHUNK_CHARS + 1))


def test_missing_neural_model_has_setup_instructions(monkeypatch, tmp_path):
    monkeypatch.setattr("speech.MODEL_DIRECTORY", tmp_path / "missing-model")
    with pytest.raises(SpeechUnavailable, match="setup_speech.py"):
        TamilSpeech()


def test_speech_cache_reuses_audio_and_evicts_least_recently_used(monkeypatch):
    calls = []

    def generate(text):
        calls.append(text)
        return text.encode("ascii")

    monkeypatch.setattr("speech.engine", lambda: SimpleNamespace(synthesize=generate))
    monkeypatch.setattr("speech._audio_cache", OrderedDict())
    monkeypatch.setattr("speech._cached_audio_bytes", 0)
    monkeypatch.setattr("speech.MAX_CACHED_AUDIO_BYTES", 6)
    assert synthesize_tamil("aaa") == b"aaa"
    assert synthesize_tamil("bbb") == b"bbb"
    assert synthesize_tamil("aaa") == b"aaa"
    assert calls == ["aaa", "bbb"]
    assert synthesize_tamil("ccc") == b"ccc"
    assert synthesize_tamil("aaa") == b"aaa"
    assert synthesize_tamil("bbb") == b"bbb"
    assert calls == ["aaa", "bbb", "ccc", "bbb"]


def test_speech_cache_does_not_store_failures_or_oversized_audio(monkeypatch):
    calls = []

    def generate(text):
        calls.append(text)
        if len(calls) == 1:
            raise SpeechUnavailable("Temporary synthesis failure")
        return b"too-large-for-cache"

    monkeypatch.setattr("speech.engine", lambda: SimpleNamespace(synthesize=generate))
    monkeypatch.setattr("speech._audio_cache", OrderedDict())
    monkeypatch.setattr("speech._cached_audio_bytes", 0)
    monkeypatch.setattr("speech.MAX_CACHED_AUDIO_BYTES", 3)
    with pytest.raises(SpeechUnavailable, match="Temporary"):
        synthesize_tamil("test")
    assert synthesize_tamil("test") == b"too-large-for-cache"
    assert synthesize_tamil("test") == b"too-large-for-cache"
    assert calls == ["test", "test", "test"]


def test_cached_speech_does_not_wait_for_other_synthesis(monkeypatch):
    started, release = Event(), Event()

    def generate(text):
        if text == "slow":
            started.set()
            assert release.wait(timeout=10)
        return text.encode("ascii")

    monkeypatch.setattr("speech.engine", lambda: SimpleNamespace(synthesize=generate))
    monkeypatch.setattr("speech._audio_cache", OrderedDict())
    monkeypatch.setattr("speech._cached_audio_bytes", 0)
    assert synthesize_tamil("ready") == b"ready"
    with ThreadPoolExecutor(max_workers=2) as pool:
        slow = pool.submit(synthesize_tamil, "slow")
        try:
            assert started.wait(timeout=5)
            assert pool.submit(synthesize_tamil, "ready").result(timeout=1) == b"ready"
        finally:
            release.set()
        assert slow.result(timeout=5) == b"slow"


def test_startup_prepares_standard_tamil_replies(monkeypatch, tmp_path):
    calls = []
    prepared = Event()
    expected = [WELCOME + "\n" + QUESTIONS["category"], *QUESTIONS.values()]

    def generate(text):
        calls.append(text)
        if len(calls) == len(expected):
            prepared.set()
        return b"test-audio"

    monkeypatch.setattr("app.synthesize_tamil", generate)
    with TestClient(create_app(f"sqlite:///{tmp_path / 'warmup.db'}")) as connection:
        assert prepared.wait(timeout=5)
        assert connection.get("/api/health").status_code == 200
    assert calls == expected


def test_slow_speech_does_not_block_fresh_conversation(client, monkeypatch):
    headers = new_session(client)
    started, release = Event(), Event()

    def slow_speech(_text):
        started.set()
        assert release.wait(timeout=10)
        return b"speech-test-audio"

    monkeypatch.setattr("app.synthesize_tamil", slow_speech)
    with ThreadPoolExecutor(max_workers=2) as pool:
        speech = pool.submit(client.post, "/api/speech", headers=headers, json={"text": "வணக்கம்"})
        try:
            assert started.wait(timeout=5)
            reset = pool.submit(client.post, "/api/reset", headers=headers).result(timeout=3)
            assert reset.status_code == 200
            assert reset.json()["state"] == {"stage": "category", "draft": {}}
        finally:
            release.set()
        assert speech.result(timeout=5).status_code == 200


def test_speech_requires_session_and_rejects_invalid_input(client):
    assert client.post("/api/speech", json={"text": "வணக்கம்"}).status_code == 401
    headers = new_session(client)
    for text in ("   ", "???", "வணக்கம்\0நண்பரே", "அ" * 4001):
        assert client.post("/api/speech", headers=headers, json={"text": text}).status_code == 422


def test_speech_failure_returns_actionable_error(client, monkeypatch):
    def unavailable(_text):
        raise SpeechUnavailable("Tamil voice data unavailable. Reinstall backend requirements.")

    monkeypatch.setattr("app.synthesize_tamil", unavailable)
    response = client.post("/api/speech", headers=new_session(client), json={"text": "வணக்கம்"})
    assert response.status_code == 503
    assert "Reinstall backend requirements" in response.json()["detail"]


def test_concurrent_local_speech_requests_are_isolated():
    texts = ["வணக்கம்", "வணக்கம்! நம்மVoice-க்கு வரவேற்கிறோம். உங்கள் பகுதியில் உள்ள பிரச்சினைகளைப் பற்றி என்னிடம் பேசலாம். நான் உதவுகிறேன்."]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(synthesize_tamil, texts))
    durations = []
    for result in results:
        with wave.open(io.BytesIO(result), "rb") as audio:
            durations.append(audio.getnframes() / audio.getframerate())
    assert 0.1 < durations[0] < 4
    assert durations[1] > durations[0] * 3
