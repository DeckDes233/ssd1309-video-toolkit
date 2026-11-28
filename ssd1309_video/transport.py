from contextlib import contextmanager
import os
import re


def serial_api():
    try:
        import serial
        from serial.tools import list_ports
    except ImportError as error:
        raise RuntimeError('Install playback support with python -m pip install ".[play]".') from error
    return serial, list_ports


def windows_api():
    try:
        import win32file
    except ImportError as error:
        raise RuntimeError('Install playback support with python -m pip install ".[play]".') from error
    return win32file


def available_ports():
    if os.name == "nt":
        api = windows_api()
        try:
            names = api.QueryDosDevice(None).split("\0")
        except api.error as error:
            raise OSError(str(error)) from error
        return sorted((name, "") for name in names if re.fullmatch(r"COM[0-9]+", name))
    _, list_ports = serial_api()
    return sorted((port.device, port.description) for port in list_ports.comports())


@contextmanager
def open_link(name, baud, usb_cdc):
    if os.name == "nt":
        link = WindowsLink(name, baud, usb_cdc)
        try:
            with link:
                yield link
        except link.api.error as error:
            raise OSError(f"{name}: {error}") from error
        return

    serial, _ = serial_api()
    link = serial.Serial(baudrate=baud, bytesize=serial.EIGHTBITS, parity=serial.PARITY_NONE,
                         stopbits=serial.STOPBITS_ONE, write_timeout=0.3, xonxoff=False,
                         rtscts=False, dsrdtr=False)
    link.dtr = usb_cdc
    link.rts = False
    link.port = name
    with link:
        yield link


class WindowsLink:
    def __init__(self, name, baud, usb_cdc):
        if not re.fullmatch(r"COM[0-9]+", name, flags=re.IGNORECASE):
            raise ValueError("Use a Windows COM port name from the ports command.")
        self.api = windows_api()
        self.name = name
        self.baud = baud
        self.usb_cdc = usb_cdc

    def __enter__(self):
        api = self.api
        self.handle = api.CreateFile("\\\\.\\" + self.name, api.GENERIC_READ | api.GENERIC_WRITE,
                                     0, None, api.OPEN_EXISTING, 0, None)
        try:
            state = api.GetCommState(self.handle)
            state.BaudRate, state.ByteSize, state.Parity, state.StopBits = self.baud, 8, 0, 0
            state.fBinary = True
            state.fParity = state.fOutxCtsFlow = state.fOutxDsrFlow = False
            state.fDsrSensitivity = state.fOutX = state.fInX = state.fAbortOnError = False
            state.fRtsControl = api.RTS_CONTROL_DISABLE
            state.fDtrControl = api.DTR_CONTROL_ENABLE if self.usb_cdc else api.DTR_CONTROL_DISABLE
            api.SetCommState(self.handle, state)
            api.SetCommTimeouts(self.handle, (0, 0, 0, 0, 300))
        except BaseException:
            self.handle.Close()
            raise
        return self

    def __exit__(self, *_exc):
        self.handle.Close()

    def write(self, packet):
        status, written = self.api.WriteFile(self.handle, packet)
        if status:
            raise OSError(f"Windows serial write failed with status {status}.")
        return written

    def flush(self):
        self.api.FlushFileBuffers(self.handle)
