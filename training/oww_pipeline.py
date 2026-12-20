"""
The openWakeWord feature pipeline, in plain numpy + onnxruntime.

Two ways to run it:
  - stream_embeddings() + window_scores() + detections() mirror the app exactly
    (FeatureExtractor.kt + WakeWordDetector.kt): 80 ms chunks, 480 samples of mel context,
    mel buffer starting with ones, two chunks in a row above the threshold.
    Use them to predict what the phone will do with a recording.
  - embed_audio() is the batch version openWakeWord's training code uses
    (AudioFeatures._get_embeddings): mel of the whole clip, windows of 76 frames every 8.
    Use it to turn audio into training features.

Only needs: numpy, scipy, onnxruntime. Works on Windows, macOS and Linux.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import onnxruntime as ort
from scipy.io import wavfile
from scipy.signal import resample_poly

SAMPLE_RATE = 16_000
CHUNK = 1280
MEL_CONTEXT = 480
MEL_BINS = 32
MEL_WINDOW = 76
EMBEDDING_SIZE = 96

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS = REPO_ROOT / "app" / "src" / "main" / "assets" / "models"


def _session(path: Path | str) -> ort.InferenceSession:
    options = ort.SessionOptions()
    options.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)
    return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


class FeatureModels:
    """The two shared models (mel spectrogram + speech embedding) bundled with the app."""

    def __init__(self, assets: Path | str = ASSETS):
        assets = Path(assets)
        self.mel = _session(assets / "melspectrogram.onnx")
        self.emb = _session(assets / "embedding_model.onnx")
        self._mel_in = self.mel.get_inputs()[0].name
        self._emb_in = self.emb.get_inputs()[0].name

    def melspectrogram(self, samples: np.ndarray) -> np.ndarray:
        """int16 or float samples -> (frames, 32), already scaled with x/10 + 2."""
        x = np.asarray(samples, dtype=np.float32)[None, :]
        out = self.mel.run(None, {self._mel_in: x})[0]
        return np.squeeze(out).reshape(-1, MEL_BINS) / 10.0 + 2.0

    def embeddings(self, windows: np.ndarray, batch: int = 256) -> np.ndarray:
        """(n, 76, 32) mel windows -> (n, 96)."""
        out = []
        for i in range(0, len(windows), batch):
            part = windows[i:i + batch, :, :, None].astype(np.float32)
            out.append(self.emb.run(None, {self._emb_in: part})[0].reshape(len(part), EMBEDDING_SIZE))
        return np.concatenate(out) if out else np.zeros((0, EMBEDDING_SIZE), np.float32)


def embed_audio(models: FeatureModels, samples: np.ndarray) -> np.ndarray:
    """Batch features of a clip: (frames, 96), one embedding per 80 ms, like openWakeWord's training."""
    spec = models.melspectrogram(samples)
    starts = range(0, spec.shape[0] - MEL_WINDOW + 1, 8)
    if len(starts) == 0:
        return np.zeros((0, EMBEDDING_SIZE), np.float32)
    windows = np.stack([spec[i:i + MEL_WINDOW] for i in starts])
    return models.embeddings(windows)


class WakeWordModel:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.session = _session(path)
        self._in = self.session.get_inputs()[0].name
        shape = self.session.get_inputs()[0].shape
        self.frames = int(shape[1])  # 16 for openWakeWord models
        if shape[2] != EMBEDDING_SIZE:
            raise ValueError(f"{path}: expected input (1, frames, 96), got {shape}")

    def score(self, features: np.ndarray) -> np.ndarray:
        """(n, frames, 96) -> (n,) scores."""
        x = np.asarray(features, dtype=np.float32)
        out = []
        for i in range(0, len(x), 512):
            part = x[i:i + 512]
            # Models exported with a fixed batch of 1 need one call per window.
            try:
                out.append(self.session.run(None, {self._in: part})[0].reshape(-1))
            except Exception:
                out.append(np.array([self.session.run(None, {self._in: w[None]})[0].reshape(-1)[0] for w in part]))
        return np.concatenate(out) if out else np.zeros(0, np.float32)


def stream_embeddings(models: FeatureModels, samples: np.ndarray) -> np.ndarray:
    """One embedding per 80 ms chunk, computed exactly like FeatureExtractor.kt: 480 samples of
    left context for the mel model, mel buffer starting with ones, last 76 mel frames."""
    history = np.zeros(0, np.float32)
    mel = np.ones((MEL_WINDOW, MEL_BINS), np.float32)
    out = []
    for i in range(len(samples) // CHUNK):
        x = np.concatenate([history, samples[i * CHUNK:(i + 1) * CHUNK].astype(np.float32)])
        history = x[-MEL_CONTEXT:]
        mel = np.concatenate([mel, models.melspectrogram(x)])[-MEL_WINDOW:]
        out.append(mel.copy())
    if not out:
        return np.zeros((0, EMBEDDING_SIZE), np.float32)
    return models.embeddings(np.stack(out))


def window_scores(wakeword: WakeWordModel, embeddings: np.ndarray) -> np.ndarray:
    """Score of every chunk (0 until enough embeddings are buffered, as in the app)."""
    n, f = len(embeddings), wakeword.frames
    scores = np.zeros(n, np.float32)
    if n >= f:
        windows = np.stack([embeddings[i - f + 1:i + 1] for i in range(f - 1, n)])
        scores[f - 1:] = wakeword.score(windows)
    return scores


def detections(scores: np.ndarray, threshold: float, patience: int = 2, refractory: int = 0) -> list[int]:
    """Chunk indices where the app would trigger (WakeWordDetector.kt), with an optional
    dead time after each hit (the app pauses after opening Claude)."""
    hits, streak, i = [], 0, 0
    while i < len(scores):
        streak = streak + 1 if scores[i] >= threshold else 0
        if streak >= patience:
            hits.append(i)
            streak = 0
            i += refractory
        i += 1
    return hits


def load_wav(path: Path | str) -> np.ndarray:
    """Any WAV -> int16 mono at 16 kHz."""
    rate, data = wavfile.read(str(path))
    if data.ndim > 1:
        data = data.mean(axis=1)
    if data.dtype == np.int16:
        x = data.astype(np.float32)
    elif data.dtype == np.int32:
        x = data.astype(np.float32) / 65536.0
    elif data.dtype == np.uint8:
        x = (data.astype(np.float32) - 128.0) * 256.0
    else:  # float WAV in -1..1
        x = data.astype(np.float32) * 32767.0
    if rate != SAMPLE_RATE:
        g = np.gcd(rate, SAMPLE_RATE)
        x = resample_poly(x, SAMPLE_RATE // g, rate // g)
    return np.clip(np.round(x), -32768, 32767).astype(np.int16)


def save_wav(path: Path | str, samples: np.ndarray):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wavfile.write(str(path), SAMPLE_RATE, samples.astype(np.int16))
