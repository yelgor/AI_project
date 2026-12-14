"""Encode native Full HD frames once per UI state, with exact chapter timings."""

import subprocess
import tempfile
from pathlib import Path

FPS = 24


class Recording:
    def __init__(self, dest):
        self.dest = dest
        self.folder = tempfile.TemporaryDirectory(dir=dest.parent)
        self.root = Path(self.folder.name)
        self.sequence = []
        self.frames = 0

    def write(self, png, ticks):
        # One tick is 1/12 s. Use a 24 Hz time base for short transitions too.
        name = f"frame-{len(self.sequence)}.png"
        (self.root / name).write_bytes(png)
        count = max(1, round(ticks * FPS / 12))
        self.sequence.append(
            f"file '{name}'\noption framerate {FPS}\nduration {count / FPS:.9f}\n"
        )
        self.frames += count
        self.last = name

    def close(self):
        if not self.sequence:
            self.folder.cleanup()
            raise RuntimeError("No footage")
        script = self.root / "frames.txt"
        script.write_text(
            "".join(self.sequence) + f"file '{self.last}'\noption framerate {FPS}\n"
        )
        output = self.root / "output.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(script),
                "-vf",
                f"fps={FPS},format=yuv420p",
                "-frames:v",
                str(self.frames),
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-crf",
                "14",
                "-preset",
                "veryfast",
                "-movflags",
                "+faststart",
                str(output),
            ],
            check=True,
        )
        output.replace(self.dest)
        self.folder.cleanup()
