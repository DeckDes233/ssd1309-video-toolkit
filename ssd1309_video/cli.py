from argparse import ArgumentParser
from pathlib import Path
import sys

import av

from .format import BAUD, BYTES_PER_FRAME, FPS, HEIGHT, WIDTH, frame_count
from .media import convert, demo, preview
from .player import load_pyaudio, play
from .transport import available_ports


def report(count):
    print(f"{count} frames | {WIDTH}×{HEIGHT} @ {FPS} fps | {count / FPS:.3f}s | {count * BYTES_PER_FRAME} bytes")


def reject_same_path(source, output):
    if source.resolve() == output.resolve() or (output.exists() and source.samefile(output)):
        raise ValueError("Use a separate input and output path.")


def convert_command(args):
    reject_same_path(args.source, args.output)
    if not 1 <= args.threshold <= 255 or not 0 <= args.dither <= 255:
        raise ValueError("Threshold must be 1–255 and dither must be 0–255.")
    report(convert(args.source, args.output, fit=args.fit, crop=args.crop, threshold=args.threshold,
                   dither=args.dither, invert=args.invert, sampling=args.sampling))


def preview_command(args):
    reject_same_path(args.frames, args.output)
    if not 1 <= args.scale <= 16:
        raise ValueError("Preview scale must be 1–16.")
    report(preview(args.frames, args.output, args.scale))


def demo_command(args):
    frames, audio = demo(args.directory)
    print(f"Wrote {frames} and {audio}.")


def list_ports(_args):
    found = available_ports()
    for name, description in found:
        print(f"{name}\t{description}" if description else name)
    if not found:
        print("No serial ports found.")


def list_audio(_args):
    audio = load_pyaudio().PyAudio()
    try:
        for index in range(audio.get_device_count()):
            device = audio.get_device_info_by_index(index)
            if device["maxOutputChannels"] >= 2:
                api = audio.get_host_api_info_by_index(device["hostApi"])["name"]
                print(f"{index}\t{api}\t{device['name']}")
    finally:
        audio.terminate()


def build_parser():
    parser = ArgumentParser(description="Convert and play 128×64 SSD1309 videos.")
    commands = parser.add_subparsers(dest="command", required=True)

    conversion = commands.add_parser("convert", help="Convert a video or animated image to raw frames")
    conversion.add_argument("source", type=Path)
    conversion.add_argument("output", type=Path)
    conversion.add_argument("--fit", choices=("contain", "cover", "stretch"), default="contain")
    conversion.add_argument("--crop", type=int, metavar=("X", "Y", "W", "H"), nargs=4)
    conversion.add_argument("--threshold", type=int, default=128)
    conversion.add_argument("--dither", type=int, default=48, help="Bayer threshold spread, 0 disables it")
    conversion.add_argument("--invert", action="store_true")
    conversion.add_argument("--sampling", choices=("center", "pulse-union"), default="center")
    conversion.set_defaults(run=convert_command)

    render = commands.add_parser("preview", help="Render a silent MP4 directly from raw frames")
    render.add_argument("frames", type=Path)
    render.add_argument("output", type=Path)
    render.add_argument("--scale", type=int, default=6)
    render.set_defaults(run=preview_command)

    animation = commands.add_parser("demo", help="Generate a synthetic animation and matching audio")
    animation.add_argument("directory", type=Path)
    animation.set_defaults(run=demo_command)

    inspection = commands.add_parser("inspect", help="Validate raw frame size and print duration")
    inspection.add_argument("frames", type=Path)
    inspection.set_defaults(run=lambda args: report(frame_count(args.frames.stat().st_size)))

    player = commands.add_parser("play", help="Send serial frames with optional audio synchronization")
    player.add_argument("frames", type=Path)
    player.add_argument("--audio", type=Path)
    player.add_argument("--port", help="Serial port reported by the ports command")
    player.add_argument("--baud", type=int, default=BAUD)
    player.add_argument("--usb-cdc", action="store_true", help="Assert DTR and omit the physical UART transmission lead")
    player.add_argument("--offset-ms", type=float, default=3, help="Extra display lead, positive sends earlier")
    player.add_argument("--intro-frames", type=int, default=0, help="Add this many frames of silence before audio")
    player.add_argument("--outro-frames", type=int, default=0, help="Add this many frames of silence after audio")
    player.add_argument("--loop", action="store_true")
    player.add_argument("--check", action="store_true", help="Validate media files without opening serial or audio devices")
    device = player.add_mutually_exclusive_group()
    device.add_argument("--audio-device", type=int)
    device.add_argument("--audio-name", help="Select a stereo output by a unique case-insensitive substring")
    player.set_defaults(run=play)

    commands.add_parser("ports", help="List serial ports").set_defaults(run=list_ports)
    commands.add_parser("audio-devices", help="List stereo outputs").set_defaults(run=list_audio)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "play" and not (args.check or args.port):
        parser.error("play requires --port for hardware playback.")
    try:
        args.run(args)
    except (OSError, ValueError, RuntimeError, av.FFmpegError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0
