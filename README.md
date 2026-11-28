# SSD1309 Video Player

把视频或逐帧动画转成 128×64、1-bit、18 fps 的 SSD1309 帧，经串口送到 OLED。电脑播放声音，播放器用音频设备的 DAC 时钟调度画面。仓库提供转换工具、合成演示、串口协议和 Raspberry Pi Pico 参考固件。

## 安装与自检

需要 Python 3.10 或更新版本。以下示例使用 Windows PowerShell。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[play]"
.\.venv\Scripts\ssd1309.exe demo out
.\.venv\Scripts\ssd1309.exe preview out/demo.bin out/demo-preview.mp4
.\.venv\Scripts\ssd1309.exe play out/demo.bin --audio out/demo.wav --check
```

`demo` 生成三秒几何动画和每秒一个短音。`preview` 从实际 OLED 字节生成静音 MP4，便于先看缩放和像素布局。`--check` 检查媒体文件和音画时长，无需连接屏幕。仅需转换时可安装 `pip install .`。在 macOS 和 Linux 安装播放功能时，PyAudio 需要可用的 PortAudio 开发库。后续示例假定虚拟环境已激活。

## 转换和制作动画

```powershell
ssd1309 convert input.mp4 out/clip.bin --fit contain --threshold 128 --dither 48
ssd1309 inspect out/clip.bin
ssd1309 preview out/clip.bin out/clip-preview.mp4
```

- `--fit contain` 保持比例并留黑边，`cover` 保持比例并居中裁切，`stretch` 铺满屏幕。`--crop X Y W H` 先裁出源画面的局部。
- `--threshold` 控制亮度分界，`--dither 0` 关闭固定屏幕坐标的 Bayer 抖动，`--invert` 翻转全屏像素。
- `--sampling center` 默认取每个 18 fps 时间段中点对应的源帧。对音符或短闪烁，`--sampling pulse-union` 合并每个时间段覆盖的亮像素，高速移动物体也会留下叠影。
- 自制动画可以用 `pack` 把 `(64, 128)` 的布尔数组写成连续帧。见 [帧格式与串口协议](docs/protocol.md)。

## 播放到 OLED

先运行 `ssd1309 ports`，把示例里的 `COM3` 换成目标串口。已有兼容接收端可沿用其固件。Pico 参考板的接线和首次烧录见 [参考固件](firmware/README.md)。

```powershell
ssd1309 ports
ssd1309 play out/demo.bin --audio out/demo.wav --port COM3
ssd1309 play out/demo.bin --audio out/demo.wav --port COM3 --usb-cdc
```

第一条 `play` 使用 460800 baud、8N1，并补偿物理 UART 线速。第二条用于参考 Pico 的原生 USB CDC。USB CDC 仍保留串口参数，但按 USB 传输估算提前量。省略 `--audio` 时使用电脑的单调时钟播放动画。Windows 默认选 WASAPI 输出，可用 `ssd1309 audio-devices` 列出设备，再用 `--audio-device N` 或 `--audio-name NAME` 选择。蓝牙或显示链路若有固定延迟，可用 `--offset-ms` 微调，正值让画面更早发送。

`--audio` 可指定独立音频文件或素材视频本身。画面和音频从各自开头对齐，文件有独立剪辑偏移时需要先对齐。若帧文件已经包含片头和片尾，用 `--intro-frames` 和 `--outro-frames` 补齐相应的静音。`--loop` 循环播放。

## 验证

```powershell
python -m unittest discover -s tests -v
```

测试使用合成帧检查页序和位序、短亮脉冲保留、预览转回帧的像素一致性、音频长度和串口调度。参考固件的编译与显示检查见 [参考固件](firmware/README.md)。
