# TimeClock i18n

A minimalist dual-dial desktop world clock with holiday & China make-up workday indicators, multi-language support, and a built-in Pomodoro timer.

一款极简风格的双表盘桌面世界时钟，支持多语言、各国节假日与中国调休补班提示，以及轻量番茄钟。

<p align="center">
  <img src="assets/clock-zh.png" alt="TimeClock dual dial preview (Chinese)" width="440" />
</p>

---

## Features / 功能亮点

- **Dual Analog Dials / 双模拟表盘**：Clean Canvas circular dials with optional 4× supersampling (`Pillow`) and Windows Acrylic translucent backdrop. / 简洁圆盘表盘，支持 `Pillow` 4 倍超采样抗锯齿与 Windows 亚克力透明背景。
- **World Time & Day Offset / 世界时钟与跨日提示**：Full IANA timezone search by clicking city names, one-click swap (`⇄`), relative day labels (`Yesterday` / `Tomorrow`), and local nighttime moon indicator. / 点击城市名搜索全量 IANA 时区，一键交换两地，自动标出跨日关系（昨天/明天）与当地夜间月亮图标。
- **Holidays & CN Make-up Workdays / 节假日与中国调休补班**：Displays local public holidays (`holidays`), China make-up workdays (`chinese_calendar`), weekend colors, and next-day reminders. / 自动识别各地区节假日、周末及中国调休补班日，并提供次日节日预告。
- **5 Languages / 五语种支持**：Chinese (`zh`), English (`en`), French (`fr`), Russian (`ru`), and Spanish (`es`), with optional secondary language display. / 支持中、英、法、俄、西五种语言与主副语言对照。
- **Minimal & Practical / 极简交互**：Borderless drag, pin/sink toggle via global hotkey (`Ctrl+Shift+T`), optional second hand (hidden by default), and a quiet Pomodoro timer in the menu. / 无边框拖拽、全局快捷键置顶/沉底（默认 `Ctrl+Shift+T`）、默认隐藏秒针（可开关）与按需呼出的番茄钟。

---

## Language Switching & Features / 语言切换与功能展示

| English · Pomodoro · Seconds · Make-up Workday<br/>英文切换 · 番茄钟专注 · 可选秒针 · 调休补班 | Français · Local Holiday & Night Indicator<br/>法语切换 · 当地节假日与夜间月亮提示 |
| :---: | :---: |
| <img src="assets/clock-en-focus.png" alt="English mode with Pomodoro timer and second hand" width="400" /> | <img src="assets/clock-fr.png" alt="French mode showing Paris and Tokyo" width="400" /> |

### Settings Panel / 设置面板

<p align="center">
  <img src="assets/clock-settings.png" alt="Settings panel alongside main clock" width="760" />
</p>

---

## Quick Start / 快速开始

### Windows (Pre-built / 开箱即用)

Download `TimeClock-v1.0.0-win64.zip` from [Releases](https://github.com/Henry-yang-happy/TimeClock/releases), extract it, and run `TimeClock.exe`.

前往 [Releases](https://github.com/Henry-yang-happy/TimeClock/releases) 下载 `TimeClock-v1.0.0-win64.zip`，解压后直接运行 `TimeClock.exe`。

### Run from Source / 源码运行

Requires Python 3.9+ / 需要 Python 3.9+：

```bash
pip install -r requirements.txt
python main_i18n.py
```

### Build with PyInstaller / 打包为可执行程序

```bat
python -m PyInstaller --noconfirm --clean TimeClock.spec
```

---

## License / 开源协议

[MIT](LICENSE)
