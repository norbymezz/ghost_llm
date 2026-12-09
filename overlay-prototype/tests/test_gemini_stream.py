from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
import time

from orchestrator.llm import gemini
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from orchestrator.llm.gemini import GeminiClient


class FakeModels:
    def __init__(self, chunks):
        self.chunks = chunks
        self.received = None

    def generate_content_stream(self, **kwargs):
        self.received = kwargs
        return iter(self.chunks)


def make_client(chunks):
    client = object.__new__(GeminiClient)
    models = FakeModels(chunks)
    client._client = SimpleNamespace(models=models)
    client._model = "test-model"
    return client, models


def test_generate_stream_yields_non_empty_chunks():
    chunks = [
        SimpleNamespace(text="Hola"),
        SimpleNamespace(text=None),
        SimpleNamespace(text=" mundo"),
        SimpleNamespace(text=""),
    ]
    client, models = make_client(chunks)

    result = list(client.generate_stream("prompt", "context"))

    assert result == ["Hola", " mundo"]
    assert models.received["model"] == "test-model"
    assert models.received["contents"] == "prompt"
    assert models.received["config"].system_instruction == "context"


def test_generate_stream_rejects_empty_prompt():
    client, _ = make_client([])

    with pytest.raises(ValueError, match="Prompt cannot be empty"):
        list(client.generate_stream("   "))

def test_generate_stream_times_out_waiting_for_first_chunk(monkeypatch):
    monkeypatch.setattr(gemini, "FIRST_CHUNK_TIMEOUT", 0.05)

    def delayed_stream(**kwargs):
        time.sleep(0.15)
        yield SimpleNamespace(text="Tarde")

    client, models = make_client([])
    models.generate_content_stream = delayed_stream

    with pytest.raises(TimeoutError, match="Volvé a capturar"):
        list(client.generate_stream("prompt"))


def test_generate_stream_does_not_timeout_after_first_chunk(monkeypatch):
    monkeypatch.setattr(gemini, "FIRST_CHUNK_TIMEOUT", 0.05)

    def delayed_stream(**kwargs):
        yield SimpleNamespace(text="Primero")
        time.sleep(0.15)
        yield SimpleNamespace(text="Segundo")

    client, models = make_client([])
    models.generate_content_stream = delayed_stream

    result = list(client.generate_stream("prompt"))

    assert result == ["Primero", "Segundo"]


def test_generate_stream_propagates_sdk_error():
    def failing_stream(**kwargs):
        raise RuntimeError("SDK failure")
        yield  # Mantiene la función como generador.

    client, models = make_client([])
    models.generate_content_stream = failing_stream

    with pytest.raises(RuntimeError, match="SDK failure"):
        list(client.generate_stream("prompt"))
