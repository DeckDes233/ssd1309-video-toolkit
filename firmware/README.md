# 接收端固件

## STM32F103C8T6 实机主控

《八目鳗穴》OLED 演示的主控为 **STM32F103C8T6 Blue Board**。电脑通过 USB 转 UART 向板上的接收固件送帧，串口参数为 460800 baud、8N1。帧头和像素数据的格式见 [串口协议](../docs/protocol.md)。

## 可选的 Raspberry Pi Pico 参考接收器

仓库里的可编译示例面向 **Raspberry Pi Pico（RP2040）** 和 **128×64 SSD1309 4 线 SPI 模块**，使用 Arduino-Pico 核心和 U8g2 的 `SSD1309_128X64_NONAME0` 初始化配置。电脑通过 Pico 原生 USB CDC 串口送帧。[Arduino-Pico 串口说明](https://arduino-pico.readthedocs.io/en/stable/serial.html) · [U8g2 SSD1309 配置](https://github.com/olikraus/u8g2/wiki/u8g2setupcpp#ssd1309-128x64_noname0)

### Pico 接线

表里的 GPIO 是 RP2040 的 GP 编号。模块应设为 4 线 SPI，且供电和输入电平都符合模块规格。仅对明确支持 3.3 V 供电的模块使用表里的 Pico 3V3 接法。模块电压或模式标记不明确时，请先查模块手册。[Pico 官方引脚图](https://pip-assets.raspberrypi.com/categories/610-raspberry-pi-pico/documents/RP-008309-DS-1-Pico-R3-A4-Pinout.pdf)

| SSD1309 模块 | Pico | 物理针脚 |
| --- | --- | ---: |
| CS | GP17 | 22 |
| CLK / D0 | GP18 | 24 |
| MOSI / DIN / D1 | GP19 | 25 |
| DC | GP20 | 26 |
| RES / RST | GP21 | 27 |
| GND | GND | 23 |
| VCC，适用于 3.3 V 模块 | 3V3(OUT) | 36 |

### Pico 编译与首次烧录

1. 在 Arduino IDE 的附加开发板管理器中添加 Arduino-Pico 的索引并安装 Raspberry Pi Pico/RP2040 开发板包。再通过库管理器安装 `U8g2`。[Arduino-Pico 安装说明](https://arduino-pico.readthedocs.io/en/stable/install.html)
2. 打开 `pico_ssd1309/pico_ssd1309.ino`，选择 **Raspberry Pi Pico**。有 USB Stack 设置时选择 **Pico SDK**。执行验证，或用下方 Arduino CLI 命令构建 UF2。
3. 首次烧录时按住 Pico 的 **BOOTSEL** 并插入 USB 数据线。出现 `RPI-RP2` 盘后，可在 Arduino IDE 中选择 **UF2 Board** 上传，也可把编译生成的 `pico_ssd1309.ino.uf2` 复制到该盘。写入后 Pico 自动重新启动。[Raspberry Pi BOOTSEL 说明](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html)
4. 用 `ssd1309 ports` 找到 Pico 的新串口。运行 `ssd1309 play out/demo.bin --audio out/demo.wav --port COM3 --usb-cdc`，替换示例端口。演示应显示四周边框、移动菱形和与短音同步的左上角闪烁。

以下命令在仓库根目录运行。Arduino-Pico 官方文档说明 Windows ARM GCC 在含非 ASCII 字符的工具链路径上可能出错，遇到该问题请把 Arduino 数据目录和编译目录设在纯 ASCII 路径下。[Arduino-Pico Windows 路径说明](https://arduino-pico.readthedocs.io/en/stable/install.html)

```powershell
$picoIndex = 'https://github.com/earlephilhower/arduino-pico/releases/download/global/package_rp2040_index.json'
arduino-cli core update-index --additional-urls $picoIndex
arduino-cli core install rp2040:rp2040 --additional-urls $picoIndex
arduino-cli lib install U8g2
arduino-cli compile --fqbn rp2040:rp2040:rpipico --output-dir out/pico firmware/pico_ssd1309
```
