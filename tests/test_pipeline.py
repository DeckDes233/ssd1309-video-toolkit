from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from ssd1309_video import BYTES_PER_FRAME, FPS, HEADER, HEIGHT, WIDTH, pack, unpack
from ssd1309_video.format import frame_count
from ssd1309_video.media import convert, demo, preview, resample
from ssd1309_video.player import SAMPLE_BYTES, aligned_audio, send_frames


class PipelineTest(TestCase):
    def test_page_order(self):
        pixels = np.zeros((HEIGHT, WIDTH), dtype=bool)
        pixels[0, 0] = pixels[7, 0] = pixels[8, 0] = pixels[-1, -1] = True
        frame = pack(pixels)
        self.assertEqual(len(frame), BYTES_PER_FRAME)
        self.assertEqual((frame[0], frame[128], frame[-1]), (0x81, 0x01, 0x80))
        self.assertTrue(np.array_equal(pixels, unpack(frame)))
        for bad_size in (0, BYTES_PER_FRAME + 1):
            with self.assertRaises(ValueError):
                frame_count(bad_size)

    def test_pulse_union_keeps_short_flash(self):
        black = np.zeros((HEIGHT, WIDTH), dtype=bool)
        pulse = black.copy()
        pulse[4, 7] = True
        frames = [(Fraction(0), Fraction(1, 100), pulse),
                  (Fraction(1, 100), Fraction(1, FPS), black)]
        center, = resample(frames)
        combined, = resample(frames, pulse_union=True)
        self.assertFalse(center.any())
        self.assertTrue(combined[4, 7])

    def test_preview_roundtrip_and_audio_duration(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            frames, audio = demo(root)
            video = root / "preview.mp4"
            recovered = root / "recovered.bin"
            self.assertEqual(preview(frames, video, 3), 3 * FPS)
            self.assertEqual(convert(video, recovered, fit="contain", crop=None, threshold=128,
                                     dither=0, invert=False, sampling="center"), 3 * FPS)
            self.assertEqual(frames.read_bytes(), recovered.read_bytes())
            pcm = aligned_audio(audio, 48000, 3 * FPS + 18, intro=9, outro=9)
            self.assertEqual(len(pcm), 4 * 48000 * SAMPLE_BYTES)
            self.assertFalse(any(pcm[: 24000 * SAMPLE_BYTES]))
            self.assertFalse(any(pcm[-24000 * SAMPLE_BYTES :]))
            with self.assertRaisesRegex(ValueError, "differ by over 80 ms"):
                aligned_audio(audio, 48000, 3 * FPS + 18, intro=0, outro=0)

    def test_serial_dispatch_skips_late_frame_and_preserves_packet_boundaries(self):
        class Link:
            def __init__(self):
                self.packets = []
                self.now = 0.0
                self.flushed = False

            def write(self, data):
                self.packets.append(data)
                if len(self.packets) == 1:
                    self.now = 0.120
                return len(data)

            def flush(self):
                self.flushed = True

            def sleep(self, delay):
                self.now += max(0.001, delay)

        link = Link()
        frames = [bytes([value]) * BYTES_PER_FRAME for value in range(4)]
        with patch("ssd1309_video.player.sleep", link.sleep):
            sent, skipped, _lag = send_frames(link, b"".join(frames), lambda: link.now, lambda: True, 0, 0)
        self.assertEqual((sent, skipped), (3, 1))
        self.assertEqual(link.packets, [HEADER + frames[index] for index in (0, 2, 3)])
        self.assertTrue(link.flushed)
