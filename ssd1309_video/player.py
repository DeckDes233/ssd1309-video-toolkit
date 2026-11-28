import math
import os
from threading import Event
from time import monotonic, sleep

import av

from .format import BITS_PER_UART_BYTE, BYTES_PER_FRAME, FPS, HEADER, frame_count
from .transport import open_link


CHANNELS = 2
SAMPLE_BYTES = 2 * CHANNELS
PREROLL = 0.35


def load_pyaudio():
    try:
        import pyaudio
    except ImportError as error:
        raise RuntimeError('Install playback support with python -m pip install ".[play]".') from error
    return pyaudio


def decode_audio(path, rate):
    resampler = av.AudioResampler(format="s16", layout="stereo", rate=rate)
    chunks = []
    with av.open(str(path)) as container:
        if not container.streams.audio:
            raise ValueError("Input has no audio stream.")
        audio = container.streams.audio[0]
        duration = audio.duration * audio.time_base if audio.duration and audio.time_base else None
        for frame in container.decode(audio):
            chunks.extend(chunk.to_ndarray().tobytes() for chunk in resampler.resample(frame))
        chunks.extend(chunk.to_ndarray().tobytes() for chunk in resampler.resample(None))
    pcm = b"".join(chunks)
    if not pcm:
        raise ValueError("Input has no decodable audio samples.")
    if duration and duration > 0:
        pcm = pcm[: round(duration * rate) * SAMPLE_BYTES]
    return pcm


def audio_device(audio, pyaudio, index, name):
    if index is not None:
        device = audio.get_device_info_by_index(index)
    elif name is not None:
        devices = [audio.get_device_info_by_index(n) for n in range(audio.get_device_count())]
        matches = [d for d in devices if d["maxOutputChannels"] >= CHANNELS and name.casefold() in d["name"].casefold()]
        if os.name == "nt":
            wasapi = audio.get_host_api_info_by_type(pyaudio.paWASAPI)["index"]
            preferred = [d for d in matches if d["hostApi"] == wasapi]
            matches = preferred or matches
        if len(matches) != 1:
            raise ValueError(f"Found {len(matches)} matching stereo outputs. Use audio-devices and --audio-device.")
        device = matches[0]
    elif os.name == "nt":
        wasapi = audio.get_host_api_info_by_type(pyaudio.paWASAPI)
        device = audio.get_device_info_by_index(wasapi["defaultOutputDevice"])
    else:
        device = audio.get_default_output_device_info()
    if device["maxOutputChannels"] < CHANNELS:
        raise ValueError("Selected device does not support stereo output.")
    return device


def send_frames(port, frames, clock, active, epoch, lead):
    count = frame_count(len(frames))
    data = memoryview(frames)
    index = sent = skipped = 0
    worst_lag = 0.0
    while index < count and active():
        deadline = epoch + index / FPS - lead
        remaining = deadline - clock()
        if remaining > 0:
            sleep(min(0.020, max(0, remaining - 0.002)))
            continue

        missed = min(count - index - 1, int(-remaining * FPS))
        index += missed
        skipped += missed
        worst_lag = max(worst_lag, -remaining - missed / FPS)
        start = index * BYTES_PER_FRAME
        packet = HEADER + data[start : start + BYTES_PER_FRAME].tobytes()
        if port.write(packet) != len(packet):
            raise OSError("Incomplete serial frame write.")
        sent += 1
        index += 1

    if sent + skipped != count:
        raise RuntimeError(f"Audio clock stopped after frame {sent + skipped}/{count}.")
    port.flush()
    return sent, skipped, worst_lag


class AudioTrack:
    def __init__(self, pcm, rate, count, lead, pyaudio):
        self.pyaudio = pyaudio
        self.rate = rate
        self.lead_samples = math.ceil(max(PREROLL, lead + 0.05) * rate)
        tail = 1 / FPS + max(0, count / FPS - len(pcm) / (SAMPLE_BYTES * rate), -lead)
        self.pcm = bytes(self.lead_samples * SAMPLE_BYTES) + pcm + bytes(math.ceil(tail * rate) * SAMPLE_BYTES)
        self.read = 0
        self.started = Event()
        self.epoch = None
        self.underflows = 0

    def callback(self, _input, count, time_info, status):
        if not self.started.is_set():
            dac = time_info["output_buffer_dac_time"]
            current = time_info["current_time"]
            if dac > 0 and 0 <= dac - current < 1:
                self.epoch = dac + self.lead_samples / self.rate
            self.started.set()
        if status & self.pyaudio.paOutputUnderflow:
            self.underflows += 1
        size = count * SAMPLE_BYTES
        block = self.pcm[self.read : self.read + size]
        self.read += size
        flag = self.pyaudio.paComplete if self.read >= len(self.pcm) else self.pyaudio.paContinue
        return block.ljust(size, b"\0"), flag


def play_audio(port, frames, lead, audio, pyaudio, device, rate, pcm):
    track = AudioTrack(pcm, rate, frame_count(len(frames)), lead, pyaudio)
    stream = audio.open(format=pyaudio.paInt16, channels=CHANNELS, rate=rate, output=True,
                        output_device_index=device["index"], frames_per_buffer=max(64, rate // 100),
                        stream_callback=track.callback, start=False)
    try:
        stream.start_stream()
        if not track.started.wait(2) or track.epoch is None:
            raise RuntimeError("Audio device did not supply a valid PortAudio DAC clock.")
        stats = send_frames(port, frames, stream.get_time, stream.is_active, track.epoch, lead)
        while stream.is_active():
            sleep(0.025)
        return (*stats, track.underflows)
    finally:
        if stream.is_active():
            stream.stop_stream()
        stream.close()


def aligned_audio(path, rate, count, intro, outro):
    pcm = decode_audio(path, rate)
    if intro + outro >= count:
        raise ValueError("Intro and outro must leave at least one frame for audio.")
    before = bytes(round(intro * rate / FPS) * SAMPLE_BYTES)
    after = bytes(round(outro * rate / FPS) * SAMPLE_BYTES)
    pcm = before + pcm + after
    audio_seconds = len(pcm) / (SAMPLE_BYTES * rate)
    if abs(audio_seconds - count / FPS) > 0.08:
        raise ValueError(f"Frame duration ({count / FPS:.3f}s) and padded audio ({audio_seconds:.3f}s) differ by over 80 ms.")
    return pcm


def play(args):
    if not math.isfinite(args.offset_ms) or abs(args.offset_ms) > 1000:
        raise ValueError("Offset must be between -1000 and 1000 milliseconds.")
    packet_bits = (len(HEADER) + BYTES_PER_FRAME) * BITS_PER_UART_BYTE
    if args.baud <= 0 or (not args.usb_cdc and args.baud <= packet_bits * FPS):
        raise ValueError(f"UART baud must exceed {packet_bits * FPS} to carry {FPS} fps.")
    if args.intro_frames < 0 or args.outro_frames < 0:
        raise ValueError("Intro and outro frame counts must be nonnegative.")
    if args.audio is None and (args.intro_frames or args.outro_frames or args.audio_name or args.audio_device is not None):
        raise ValueError("Audio device and silence options require --audio.")

    lead = (0 if args.usb_cdc else packet_bits / args.baud) + args.offset_ms / 1000
    frames = args.frames.read_bytes()
    count = frame_count(len(frames))
    if args.check:
        if args.audio:
            aligned_audio(args.audio, 48000, count, args.intro_frames, args.outro_frames)
        print(f"Validated {count} frames ({count / FPS:.3f}s){' and audio duration' if args.audio else ''}.")
        return

    pyaudio = load_pyaudio() if args.audio else None
    audio = pyaudio.PyAudio() if pyaudio else None
    try:
        if audio:
            device = audio_device(audio, pyaudio, args.audio_device, args.audio_name)
            rate = round(device["defaultSampleRate"])
            audio.is_format_supported(rate, output_device=device["index"], output_channels=CHANNELS,
                                      output_format=pyaudio.paInt16)
            pcm = aligned_audio(args.audio, rate, count, args.intro_frames, args.outro_frames)
            print(f"Audio output {device['name']}")

        with open_link(args.port, args.baud, args.usb_cdc) as link:
            sleep(0.5)
            print(f"{args.port} @ {args.baud} | {count} frames | display lead {lead * 1000:.1f} ms", flush=True)
            while True:
                if audio:
                    sent, skipped, lag, underflows = play_audio(link, frames, lead, audio, pyaudio, device, rate, pcm)
                else:
                    epoch = monotonic() + max(0.05, lead + 0.05)
                    sent, skipped, lag = send_frames(link, frames, monotonic, lambda: True, epoch, lead)
                    underflows = 0
                print(f"Sent {sent}/{count} frames | skipped {skipped} | max dispatch lag {lag * 1000:.1f} ms"
                      f" | audio underflows {underflows}", flush=True)
                if not args.loop:
                    break
    finally:
        if audio:
            audio.terminate()
