"""Integration check: no-speech audio must not become a caption.

Opt in with the same model variable as ``test_whisper.py``:

    LIEBAD_TEST_MODEL  local CTranslate2 Whisper directory
"""

from __future__ import annotations

import math
import os
import unittest
from pathlib import Path

from liebad.contracts import (
    FRAME_SAMPLES,
    SAMPLE_RATE,
    AudioBlock,
    CaptionOptions,
)
from liebad.session import CaptionSession
from liebad.whisper_recognizer import WhisperRecognizer

try:  # discovery starts inside tests/integration
    from test_whisper import normalize, read_mono_wav
except ImportError:  # pragma: no cover - discovery from tests/
    from .test_whisper import normalize, read_mono_wav


def tone(seconds: float = 3.0, amplitude: float = 0.15) -> list[float]:
    return [
        amplitude * math.sin(2 * math.pi * 440 * index / SAMPLE_RATE)
        for index in range(int(SAMPLE_RATE * seconds))
    ]


def music(seconds: float = 3.0) -> list[float]:
    """Synthesize overlapping sine notes; a stand-in for music without vocals."""

    notes = (261.63, 329.63, 392.0, 523.25)
    samples = []
    for index in range(int(SAMPLE_RATE * seconds)):
        moment = index / SAMPLE_RATE
        envelope = min(1.0, moment / 0.02, (seconds - moment) / 0.02)
        value = sum(
            0.12 * math.sin(2 * math.pi * note * moment + offset)
            for offset, note in enumerate(notes)
        )
        samples.append(value * envelope)
    return samples


class ToneSource:
    """Deliver a fixed tone as 20 ms blocks, then end."""

    def __init__(self, samples: list[float]) -> None:
        self._samples = samples
        self.stop_calls = 0

    def blocks(self):
        for offset in range(0, len(self._samples), FRAME_SAMPLES):
            chunk = tuple(self._samples[offset : offset + FRAME_SAMPLES])
            yield AudioBlock(samples=chunk, start_sample=offset)

    def request_stop(self) -> None:
        self.stop_calls += 1


class NoSpeechIntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.model = os.environ.get("LIEBAD_TEST_MODEL")
        if not self.model:
            self.skipTest("missing LIEBAD_TEST_MODEL")

    def recognizer(self) -> WhisperRecognizer:
        return WhisperRecognizer(Path(self.model), vad_filter=True)

    def test_tone_window_returns_empty_text(self) -> None:
        self.assertEqual(self.recognizer().recognize(tone()), "")

    def test_tone_session_produces_no_caption(self) -> None:
        self.assert_no_caption(tone())

    def test_music_session_produces_no_caption(self) -> None:
        self.assert_no_caption(music())

    def assert_no_caption(self, samples: list[float]) -> None:
        snapshots = []
        session = CaptionSession(
            ToneSource(samples),
            self.recognizer(),
            snapshots.append,
            CaptionOptions(
                partial_interval_ms=400,
                pause_duration_ms=1200,
                speech_rms_threshold=0.02,
                min_speech_ms=300,
            ),
        )

        snapshot = session.run()

        self.assertEqual(snapshot.final, ())
        self.assertEqual(snapshot.draft, "")

    def test_vad_keeps_recorded_speech(self) -> None:
        values = {
            name: os.environ.get(name)
            for name in ("LIEBAD_TEST_WAV", "LIEBAD_TEST_KEYWORD")
        }
        missing = [name for name, value in values.items() if not value]
        if missing:
            self.skipTest("missing " + ", ".join(missing))

        samples = normalize(read_mono_wav(Path(values["LIEBAD_TEST_WAV"])))
        text = self.recognizer().recognize(samples)

        self.assertTrue(text, "empty transcript")
        self.assertIn(values["LIEBAD_TEST_KEYWORD"], "".join(text.split()))


if __name__ == "__main__":
    unittest.main()
