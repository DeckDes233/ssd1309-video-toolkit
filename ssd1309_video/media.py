from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import wave

import av
import numpy as np
from PIL import Image, ImageOps

from .format import BYTES_PER_FRAME, FPS, HEIGHT, WIDTH, frame_count, unpack, write_frames


BAYER = np.array(
    [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]],
    dtype=float,
)
SCREEN_DITHER = np.tile((BAYER - 7.5) / 15, (HEIGHT // 4, WIDTH // 4))


def display_pixels(frame, fit, crop, threshold, dither, invert):
    image = frame.to_image().convert("L")
    if crop is not None:
        x, y, width, height = crop
        if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > image.width or y + height > image.height:
            raise ValueError(f"Crop must fit inside the {image.width}×{image.height} source frame.")
        image = image.crop((x, y, x + width, y + height))

    size = (WIDTH, HEIGHT)
    if fit == "cover":
        image = ImageOps.fit(image, size, method=Image.Resampling.LANCZOS)
    elif fit == "stretch":
        image = image.resize(size, Image.Resampling.LANCZOS)
    else:
        scale = min(WIDTH / image.width, HEIGHT / image.height)
        fitted = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        picture = image.resize(fitted, Image.Resampling.LANCZOS)
        image = Image.new("L", size)
        image.paste(picture, ((WIDTH - picture.width) // 2, (HEIGHT - picture.height) // 2))

    levels = np.clip(threshold + SCREEN_DITHER * dither, 1, 255)
    return (np.asarray(image) >= levels) ^ invert


def video_intervals(source):
    """Yield decoded frames with their half-open presentation intervals."""
    with av.open(str(source)) as container:
        if not container.streams.video:
            raise ValueError("Input has no video stream.")
        stream = container.streams.video[0]
        step = Fraction(1, 1) / (stream.average_rate or FPS)
        decoded = iter(container.decode(stream))
        previous = next(decoded, None)
        if previous is None:
            raise ValueError("Input has no decodable video frames.")

        origin = previous.pts * previous.time_base if previous.pts is not None else None
        start = Fraction(0)
        for current in decoded:
            if current.pts is None:
                end = start + step
            else:
                stamp = current.pts * current.time_base
                if origin is None:
                    origin = stamp - start - step
                end = stamp - origin
            if end < start:
                raise ValueError("Video presentation timestamps are out of order.")
            if end > start:
                yield start, end, previous
                step = end - start
            previous, start = current, end

        duration = getattr(previous, "duration", None)
        if duration and previous.time_base:
            end = start + duration * previous.time_base
        elif stream.duration and stream.time_base and stream.duration * stream.time_base > start:
            end = stream.duration * stream.time_base
        else:
            end = start + step
        yield start, end, previous


def resample(intervals, pulse_union=False):
    """Resample contiguous presentation intervals onto the OLED clock."""
    index = 0
    combined = np.zeros((HEIGHT, WIDTH), dtype=bool)
    end = Fraction(0)
    for _start, end, pixels in intervals:
        if pulse_union:
            while Fraction(index, FPS) < end:
                combined |= pixels
                if Fraction(index + 1, FPS) > end:
                    break
                yield combined
                combined = np.zeros_like(combined)
                index += 1
        else:
            while Fraction(2 * index + 1, 2 * FPS) < end:
                yield pixels
                index += 1

    if end and (index == 0 or Fraction(2 * index + 1, 2 * FPS) <= end):
        yield combined if pulse_union else pixels


def convert(source, target, *, fit, crop, threshold, dither, invert, sampling):
    intervals = (
        (start, end, display_pixels(frame, fit, crop, threshold, dither, invert))
        for start, end, frame in video_intervals(source)
    )
    return write_frames(target, resample(intervals, pulse_union=sampling == "pulse-union"))


def preview(source, target, scale):
    count = frame_count(source.stat().st_size)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as directory, source.open("rb") as raw:
        temporary = Path(directory) / "preview.mp4"
        with av.open(str(temporary), mode="w") as movie:
            video = movie.add_stream("libx264", rate=FPS)
            video.width, video.height = WIDTH * scale, HEIGHT * scale
            video.pix_fmt = "yuv420p"
            video.options = {"crf": "10"}
            for index in range(count):
                pixels = np.uint8(unpack(raw.read(BYTES_PER_FRAME))) * 255
                enlarged = pixels.repeat(scale, axis=0).repeat(scale, axis=1)
                frame = av.VideoFrame.from_ndarray(enlarged, format="gray")
                frame.pts, frame.time_base = index, Fraction(1, FPS)
                for packet in video.encode(frame):
                    movie.mux(packet)
            for packet in video.encode():
                movie.mux(packet)
        temporary.replace(target)
    return count


def demo(directory):
    """Generate three seconds of geometry and matching tone cues."""
    seconds = 3
    y, x = np.indices((HEIGHT, WIDTH))

    def animation():
        for index in range(seconds * FPS):
            x_center = 14 + 2 * index
            y_center = round(31 + 15 * np.sin(index * np.pi / FPS))
            border = (x == 0) | (x == WIDTH - 1) | (y == 0) | (y == HEIGHT - 1)
            moving = (np.abs(x - x_center) + np.abs(y - y_center)) <= 8
            markers = ((x % 16 == 0) & (y == 62)) | ((y % 8 == 0) & (x == 1))
            beat = (index % FPS < 3) & (y < 5) & (x < 5)
            yield border | moving | markers | beat

    frames = directory / "demo.bin"
    audio = directory / "demo.wav"
    write_frames(frames, animation())
    rate = 48000
    t = np.arange(seconds * rate) / rate
    phase = (t % 1) / 0.125
    envelope = np.sin(np.pi * np.minimum(phase, 1)) ** 2
    tone = 7000 * envelope * np.sin(2 * np.pi * 440 * t)
    with wave.open(str(audio), "wb") as output:
        output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        output.writeframes(tone.astype("<i2").tobytes())
    return frames, audio
