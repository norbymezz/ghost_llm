from __future__ import annotations

import asyncio
import queue
import sys
import threading
from pathlib import Path
from types import MethodType, SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orchestrator.stt.gemini_live import GeminiLiveSpeechToTextClient


class FakeSession:
    def __init__(self):
        self.sent = []
        self.finished = asyncio.Event()

    async def send_realtime_input(self, **kwargs):
        self.sent.append(kwargs)

        if kwargs.get("audio_stream_end"):
            self.finished.set()


class FakeConnection:
    def __init__(self, session):
        self.session = session

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeLive:
    def __init__(self):
        self.sessions = []
        self.configs = []

    def connect(self, model, config):
        session = FakeSession()
        self.sessions.append(session)
        self.configs.append(config)
        return FakeConnection(session)


def make_client():
    client = GeminiLiveSpeechToTextClient.__new__(
        GeminiLiveSpeechToTextClient
    )

    fake_live = FakeLive()

    client._client = SimpleNamespace(
        aio=SimpleNamespace(
            live=fake_live
        )
    )
    client._model = "test-model"
    client._audio_queue = queue.Queue(maxsize=5)
    client._audio_queue_lock = threading.Lock()
    client._stopping = False
    client._thread = None
    client._connected = threading.Event()
    client._resume_handle = None
    client._go_away = threading.Event()
    client._error = None
    client._on_partial = None
    client._on_final = None

    return client, fake_live


def test_go_away_reconnects_and_preserves_queued_audio():
    client, fake_live = make_client()

    async def fake_receive(self, session):
        if session is fake_live.sessions[0]:
            await asyncio.sleep(0)

            self._resume_handle = "resume-handle-1"
            self._audio_queue.put_nowait(b"pending-audio")
            self._audio_queue.put_nowait(None)
            self._go_away.set()
        else:
            await session.finished.wait()

    client._receive_transcription = MethodType(
        fake_receive,
        client,
    )

    asyncio.run(client._run())

    assert len(fake_live.sessions) == 2

    handles = [
        config.session_resumption.handle
        for config in fake_live.configs
    ]
    assert handles == [None, "resume-handle-1"]

    assert fake_live.sessions[0].sent == []

    second_session_audio = [
        item["audio"].data
        for item in fake_live.sessions[1].sent
        if "audio" in item
    ]
    assert second_session_audio == [b"pending-audio"]

    assert fake_live.sessions[1].sent[-1].get(
        "audio_stream_end"
    ) is True


def test_requested_stop_does_not_reconnect():
    client, fake_live = make_client()

    async def fake_receive(self, session):
        self._signal_stop()
        await session.finished.wait()

    client._receive_transcription = MethodType(
        fake_receive,
        client,
    )

    asyncio.run(client._run())

    assert len(fake_live.sessions) == 1
    assert client._stopping is True
    assert client._error is None

def test_audio_in_flight_is_retried_after_go_away():
    client, fake_live = make_client()

    original_connect = fake_live.connect

    def connect_with_failure(model, config):
        connection = original_connect(model, config)
        session = connection.session

        if len(fake_live.sessions) == 1:
            original_send = session.send_realtime_input

            async def fail_during_audio_send(**kwargs):
                if "audio" in kwargs:
                    await asyncio.sleep(0)
                    client._go_away.set()
                    raise RuntimeError(
                        "Simulated connection close during audio send"
                    )

                await original_send(**kwargs)

            session.send_realtime_input = fail_during_audio_send

        return connection

    fake_live.connect = connect_with_failure

    client._audio_queue.put_nowait(b"audio-in-flight")
    client._audio_queue.put_nowait(None)

    async def fake_receive(self, session):
        if session is fake_live.sessions[0]:
            self._resume_handle = "resume-handle-1"
            await asyncio.Event().wait()
        else:
            await session.finished.wait()

    client._receive_transcription = MethodType(
        fake_receive,
        client,
    )

    asyncio.run(client._run())

    assert len(fake_live.sessions) == 2

    second_session_audio = [
        item["audio"].data
        for item in fake_live.sessions[1].sent
        if "audio" in item
    ]

    assert second_session_audio == [b"audio-in-flight"]
    assert fake_live.sessions[1].sent[-1].get(
        "audio_stream_end"
    ) is True

def test_go_away_waits_for_late_resumption_handle():
    client, fake_live = make_client()

    async def fake_receive(self, session):
        if session is fake_live.sessions[0]:
            self._go_away.set()
            await asyncio.sleep(5.1)
            self._resume_handle = "late-resume-handle"
        else:
            self._audio_queue.put_nowait(None)
            await session.finished.wait()

    client._receive_transcription = MethodType(
        fake_receive,
        client,
    )

    asyncio.run(client._run())

    assert len(fake_live.sessions) == 2
    assert fake_live.configs[1].session_resumption.handle == (
        "late-resume-handle"
    )
    assert client._error is None
