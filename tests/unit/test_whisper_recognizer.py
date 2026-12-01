"""Unit tests for the Whisper recognizer's configuration checks."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from liebad.whisper_recognizer import MODEL_ENV, WhisperRecognizer, model_dir_from_env

try:  # discovery starts inside tests/unit, so the helper is importable directly
    from scratch import remove, scratch_dir
except ImportError:  # pragma: no cover - discovery from tests/
    from .scratch import remove, scratch_dir


def make_dir() -> Path:
    return scratch_dir("liebad-model")


def valid_model_dir() -> Path:
    folder = make_dir()
    (folder / "model.bin").write_bytes(b"")
    (folder / "tokenizer.json").write_text("{}", encoding="utf-8")
    return folder


class FakeWhisperModel:
    """Record constructor and transcribe arguments without loading weights."""

    instances: list["FakeWhisperModel"] = []

    def __init__(self, *_args, **kwargs) -> None:
        self.init_kwargs = kwargs
        self.calls: list[dict] = []
        FakeWhisperModel.instances.append(self)

    def transcribe(self, _audio, **kwargs):
        self.calls.append(kwargs)
        return iter((SimpleNamespace(text="你好"),)), SimpleNamespace()


class ModelDirFromEnvTest(unittest.TestCase):
    def test_missing_variable_is_explained(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError) as raised:
                model_dir_from_env()

        self.assertIn(MODEL_ENV, str(raised.exception))

    def test_directory_without_weights_is_rejected(self) -> None:
        folder = make_dir()
        self.addCleanup(remove, folder)

        with mock.patch.dict(os.environ, {MODEL_ENV: str(folder)}):
            with self.assertRaises(FileNotFoundError) as raised:
                model_dir_from_env()

        self.assertIn("model.bin", str(raised.exception))
        with self.assertRaises(FileNotFoundError):
            WhisperRecognizer(folder)


class VadFilterTest(unittest.TestCase):
    def setUp(self) -> None:
        FakeWhisperModel.instances = []
        self.folder = valid_model_dir()
        self.addCleanup(remove, self.folder)

    def build(self, **kwargs) -> WhisperRecognizer:
        with mock.patch("liebad.whisper_recognizer.WhisperModel", FakeWhisperModel):
            recognizer = WhisperRecognizer(self.folder, **kwargs)
        return recognizer

    def test_vad_gate_skips_window_without_speech(self) -> None:
        recognizer = self.build(vad_filter=True)

        with mock.patch(
            "liebad.whisper_recognizer.get_speech_timestamps", return_value=[]
        ):
            text = recognizer.recognize([0.1] * 1600)

        self.assertEqual(text, "")
        self.assertEqual(FakeWhisperModel.instances[-1].calls, [])

    def test_vad_gate_keeps_the_original_decode_for_speech(self) -> None:
        recognizer = self.build(vad_filter=True)

        with mock.patch(
            "liebad.whisper_recognizer.get_speech_timestamps",
            return_value=[{"start": 0, "end": 1600}],
        ):
            text = recognizer.recognize([0.1] * 1600)

        self.assertEqual(text, "你好")
        model = FakeWhisperModel.instances[-1]
        self.assertFalse(model.calls[-1]["vad_filter"])

    def test_vad_filter_defaults_to_off(self) -> None:
        recognizer = self.build()

        with mock.patch(
            "liebad.whisper_recognizer.get_speech_timestamps",
            side_effect=AssertionError("gate must not run"),
        ):
            text = recognizer.recognize([0.1] * 1600)

        self.assertEqual(text, "你好")
        model = FakeWhisperModel.instances[-1]
        self.assertFalse(model.calls[-1]["vad_filter"])

    def test_warm_up_still_runs_without_vad(self) -> None:
        recognizer = self.build(vad_filter=True)

        recognizer.warm_up()

        model = FakeWhisperModel.instances[-1]
        self.assertFalse(model.calls[-1]["vad_filter"])


if __name__ == "__main__":
    unittest.main()
