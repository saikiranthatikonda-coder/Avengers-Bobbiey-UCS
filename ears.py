"""EARS · Silero VAD, live (v10). Is a person speaking right now?

Until v9.20 BUCS decided that by loudness: anything 4.5 times louder than the room started a recording, so a door, a cough
or a keyboard woke Whisper, and quiet speech was missed. Silero VAD (github.com/snakers4/silero-vad, MIT) is a small neural
network that knows speech from noise. It looks at every 32 ms of the microphone, takes well under a millisecond, and runs
on this PC only: nothing is recorded or sent for it.

The model file comes with faster-whisper, so there is nothing extra to install. When it is missing, voice.py keeps using the
loudness rule and says so in the command centre.
"""

from __future__ import annotations

import os
import time

FRAME, CONTEXT = 512, 64              # samples at 16 kHz: 32 ms, plus the 4 ms before it
ON, OFF = 0.5, 0.35                   # Silero's own thresholds: speech starts at, speech has stopped below
END_MS = 500                          # silence that ends a request (the loudness rule needs 700)
MIN_VOICED = 3                        # packets of 50 ms that must sound like a voice before Whisper is asked
LEVEL, MAX_GAIN = 6000.0, 24.0        # a quiet laptop microphone is lifted to this peak before the model listens


def model_files() -> list[str]:
    """The Silero files inside faster-whisper: v5 as two parts (1.1), v6 as one (1.2 and later)."""
    try:
        from importlib.util import find_spec
        folder = os.path.join(os.path.dirname(find_spec("faster_whisper").origin), "assets")
        names = sorted(n for n in os.listdir(folder) if n.startswith("silero") and n.endswith(".onnx"))
    except Exception:
        return []
    one = [n for n in names if "encoder" not in n and "decoder" not in n]
    return [os.path.join(folder, n) for n in (one[-1:] or names)]


class Silero:
    """The network itself, one frame at a time, remembering what came before."""

    def __init__(self, files: list[str] | None = None) -> None:
        import numpy as np
        import onnxruntime as ort
        files = files or model_files()
        if not files:
            raise FileNotFoundError("the Silero model is not installed (it comes with faster-whisper)")
        o = ort.SessionOptions()
        o.inter_op_num_threads = o.intra_op_num_threads = 1       # tiny model: more threads only cost time
        o.log_severity_level = 3
        self.np = np
        self.nets = [ort.InferenceSession(f, o, providers=["CPUExecutionProvider"]) for f in files]
        self.nets.sort(key=lambda s: "state" in {i.name for i in s.get_inputs()})       # encoder first
        self.version = "v6" if "v6" in files[0] else "v5"
        self.reset()

    def reset(self) -> None:
        z = self.np.zeros
        self.context = z(CONTEXT, dtype="float32")
        self.state = z((2, 1, 128), dtype="float32")
        self.h, self.c = z((1, 1, 128), dtype="float32"), z((1, 1, 128), dtype="float32")

    def __call__(self, frame) -> float:
        """Probability of speech in 512 samples (-1..1)."""
        np = self.np
        x = np.concatenate([self.context, frame]).astype("float32")[None, :]
        self.context = x[0, -CONTEXT:]
        if len(self.nets) == 2:
            e = self.nets[0].run(None, {"input": x})[0].reshape(1, 128)
            out, self.state = self.nets[1].run(None, {"input": e, "state": self.state})
        else:
            names = {i.name for i in self.nets[0].get_inputs()}
            if "h" in names:
                out, self.h, self.c = self.nets[0].run(None, {"input": x, "h": self.h, "c": self.c})
            else:
                out, self.state = self.nets[0].run(None, {"input": x, "state": self.state, "sr": np.array(16000, dtype="int64")})
        return float(np.asarray(out).reshape(-1)[-1])


class Ear:
    """Feed it microphone packets of any size; it answers with the speech probability of the newest one."""

    def __init__(self, model=None) -> None:
        self.model = model or Silero()
        self.left = None
        self.peak = LEVEL
        self.p = 0.0
        self.frames = 0
        self.ms = 0.0                                             # moving average per frame

    def feed(self, samples) -> float:
        """int16 samples at 16 kHz -> 0..1. The highest frame counts, so a short word is not averaged away."""
        import numpy as np
        x = np.asarray(samples, dtype="float32")
        if x.size:
            self.peak = max(float(np.max(np.abs(x))), self.peak * 0.995, 150.0)
        x = np.clip(x * min(MAX_GAIN, max(1.0, LEVEL / self.peak)) / 32768.0, -1.0, 1.0)
        if self.left is not None:
            x = np.concatenate([self.left, x])
        best, t0, n = None, time.perf_counter(), 0
        while len(x) - n * FRAME >= FRAME:
            p = self.model(x[n * FRAME:(n + 1) * FRAME])
            best = p if best is None else max(best, p)
            n += 1
        self.left = x[n * FRAME:]
        if n:
            self.frames += n
            self.ms = 0.95 * self.ms + 0.05 * (time.perf_counter() - t0) * 1000 / n if self.ms else (time.perf_counter() - t0) * 1000 / n
            self.p = best
        return self.p

    def reset(self) -> None:
        self.left, self.p = None, 0.0
        if hasattr(self.model, "reset"):
            self.model.reset()


def load() -> tuple[Ear | None, str]:
    """(ear, "") or (None, why the loudness rule is used instead)."""
    if os.getenv("BUCS_SILERO", "1") == "0":
        return None, "switched off (BUCS_SILERO=0)"
    try:
        ear = Ear()
        ear.feed([0] * FRAME)                                     # the first run is slow; do it now
        ear.reset()
        return ear, ""
    except Exception as e:
        return None, f"{type(e).__name__}: {str(e)[:120]}"
