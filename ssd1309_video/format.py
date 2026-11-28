from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

WIDTH = 128
HEIGHT = 64
FPS = 18
BYTES_PER_FRAME = WIDTH * HEIGHT // 8
HEADER = b"\xA5\x5A"
BAUD = 460800
BITS_PER_UART_BYTE = 10


def pack(pixels):
    """Pack a top-down array of boolean pixels in SSD1309 page order."""
    pixels = np.asarray(pixels, dtype=bool)
    if pixels.shape != (HEIGHT, WIDTH):
        raise ValueError(f"Expected a {WIDTH}×{HEIGHT} pixel array.")
    columns = pixels.reshape(HEIGHT // 8, 8, WIDTH).transpose(0, 2, 1)
    return np.packbits(columns, axis=2, bitorder="little").tobytes()


def unpack(frame):
    """Unpack a 1024-byte display frame into a top-down boolean array."""
    if len(frame) != BYTES_PER_FRAME:
        raise ValueError(f"Expected {BYTES_PER_FRAME} frame bytes.")
    pages = np.frombuffer(frame, dtype=np.uint8).reshape(HEIGHT // 8, WIDTH, 1)
    return np.unpackbits(pages, axis=2, bitorder="little").transpose(0, 2, 1).reshape(HEIGHT, WIDTH).astype(bool)


def frame_count(size):
    count, remainder = divmod(size, BYTES_PER_FRAME)
    if not count or remainder:
        raise ValueError(f"Expected a nonempty file of complete {BYTES_PER_FRAME}-byte frames.")
    return count


def write_frames(path, pixels):
    """Write complete frames to a temporary sibling before replacing output."""
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    temp = NamedTemporaryFile(dir=path.parent, delete=False)
    temp_path = Path(temp.name)
    try:
        with temp:
            for frame in pixels:
                temp.write(pack(frame))
                count += 1
        if not count:
            raise ValueError("No video frames were produced.")
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)
    return count
