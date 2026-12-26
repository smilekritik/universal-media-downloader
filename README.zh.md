# Universal Media Downloader

<p align="center">
  <img src="assets/icon.png" alt="Logo" width="128" height="128">
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.ru.md">Русский</a> ·
  <a href="README.uk.md">Українська</a> ·
  <b>简体中文</b>
</p>

<p align="center">
  基于 yt-dlp 和 PyQt6 的桌面应用，可下载视频、音频和封面。
</p>

## 此版本的新增功能

本版本由 [smilekritik](https://github.com/smilekritik) 维护，基于 [Magerko 的 Universal Media Downloader](https://github.com/Magerko/universal-media-downloader)。

- **下载前选择格式。** 在主界面选择视频、音频、封面和字幕。展开格式列表即可比较分辨率、帧率、编码、语言、码率和预计文件大小。
- **在 Windows 上下载电影和剧集。** 在支持的 KinoSave 和 Yummy Anime 页面上，选择播放器、配音、单集或整季。整季会存入独立文件夹。
- **自动切换播放器。** 下载失败时，应用会查找相同剧集和音轨，并保留画质上限。选择最高 1080p 时也可下载 720p。播放器顺序取决于最近的结果，可在设置中查看。
- **三种 Coub 模式。** 默认保存一次播放的视频，也可循环视频直到音频结束，或一次下载并保存两个版本。
- **下载记录与账号设置。** 下载项显示检测到的实际音视频参数。历史记录可切换表格和卡片视图。分步向导可帮助选择浏览器配置文件或 cookies.txt。

## Windows 版本

**[下载最新 Windows x64 版本](https://github.com/smilekritik/universal-media-downloader/releases/latest)**。可选择文件名以 `-setup.exe` 结尾的安装包，或完整解压 ZIP 后运行 `UniversalMediaDownloader.exe`。两种版本均包含 FFmpeg。从 1.3.0 起，打包后的程序会在此仓库检查更新。安装目录与原版分开，但设置和历史记录共用，请先关闭另一个版本再启动。

自动选择播放器需要 Microsoft Edge WebView2 Runtime。可用性取决于网页和音轨。受 DRM 保护或要求单独登录的媒体可能无法下载。

## 功能

- 支持 YouTube、TikTok、Instagram、VK、RuTube、Twitch、Kick 等 yt-dlp 支持的网站。
- 可添加播放列表、拖放链接和 `.txt` 文件、按时间裁剪视频以及限制并行下载速度。
- 可保留原始音频或转换为 128、192 或 320 kbps 的 MP3。
- 可选亮色或暗色主题，界面支持简体中文、英语、俄语、乌克兰语、法语和西班牙语。

## 从源码运行

需要 Python 3.10+。

```bash
git clone https://github.com/smilekritik/universal-media-downloader.git
cd universal-media-downloader
```

如需使用 Windows x64 播放器，请在启动应用或使用 PyInstaller 打包前，从项目根目录运行以下命令。脚本会从 NuGet 下载固定版本的 Microsoft.Web.WebView2，验证 SHA-256 并将播放器编译到 `vendor/player`。备用的 Qt WebEngine 播放器功能有限。

```powershell
powershell.exe -NoProfile -File tools/build-player.ps1
```

使用 [uv](https://docs.astral.sh/uv/#installation)：

```bash
uv run main.py
```

或使用 pip：

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

运行测试：`pip install pytest`，然后 `python -m pytest`。

### FFmpeg

FFmpeg 用于合并视频和音频、转换格式以及提取音频。Windows 发行版已内置。从源码运行时，应用按以下顺序使用找到的第一个：应用旁边（`ffmpeg/`、`assets/ffmpeg/bin/`），然后是 `PATH`。仓库本身不包含 FFmpeg 二进制文件，它们由发布工作流在构建时下载。没有 FFmpeg 时应用仍可启动，并可下载无需合并的文件。

```powershell
winget install FFmpeg          # Windows
```
```bash
brew install ffmpeg            # macOS
sudo apt install ffmpeg        # Debian/Ubuntu
sudo dnf install ffmpeg        # Fedora
sudo pacman -S ffmpeg          # Arch
```

**macOS：已安装却提示“未找到 FFmpeg”。** 不是从终端启动的应用不一定继承 Homebrew 设置的 `PATH`。请从终端启动应用，或把二进制文件复制到项目旁：

```bash
mkdir -p assets/ffmpeg/bin
cp "$(which ffmpeg)" assets/ffmpeg/bin/ffmpeg
chmod +x assets/ffmpeg/bin/ffmpeg
```

### Deno（用于 YouTube）

YouTube 只向能运行 JavaScript 的程序提供部分格式。没有 Deno 也能下载，但画质列表中可能缺少最高分辨率。“关于”页会显示是否找到 Deno，并提供安装命令。

```powershell
irm https://deno.land/install.ps1 | iex      # Windows
```
```bash
curl -fsSL https://deno.land/install.sh | sh  # macOS / Linux
```

从源码运行时，“关于”页中的“检查更新”可以通过 pip 更新 yt-dlp 本身。

## 使用方法

1. 选择视频、音频或封面并粘贴链接。按 Enter 立即下载，或将任务添加到队列。
2. 打开格式列表并选择视频和音轨。≈ 表示预计大小。下载封面时可选择分辨率。
3. 在受支持的电影或剧集页面上选择配音或集数。也可以手动打开播放器。

## 截图

![示例视频格式和音轨选择](screenshots/formats-en.png)

![下载界面，最高画质为 1080p](screenshots/downloads-en.png)

## 项目结构

```
├── app/                    # 应用代码
│   ├── main_window.py      # 主窗口
│   ├── download_manager.py # 下载队列
│   ├── download_task.py    # 任务模型
│   ├── threads.py          # 工作线程（信息、下载、缩略图）
│   ├── ydl_options.py      # 由设置生成的 yt-dlp 选项
│   ├── settings_tab.py     # 设置页
│   ├── history_tab.py      # 历史页
│   ├── update_checker.py   # yt-dlp 与应用版本检查
│   ├── translation.py      # 本地化
│   └── version.py          # 应用版本
├── assets/                 # 图标、徽标和翻译（en、ru、uk、zh、fr、es）
├── tools/                  # WebView2 (Windows x64)
├── tests/                  # pytest
├── main.py                 # 入口
├── requirements.txt        # Python 依赖
└── UniversalMediaDownloader.spec, installer.iss  # Windows 构建（见 .github/workflows）
```

## 已知问题

**YouTube 无法使用，提示“Signature solving failed”。** yt-dlp 访问 YouTube 需要 JavaScript 运行时。请安装 Deno（见上文）并重启应用。

**VK 视频因字幕而下载失败。** yt-dlp 无法保存某些 VK 字幕格式（[yt-dlp#17321](https://github.com/yt-dlp/yt-dlp/issues/17321)）。此时应用会在不带字幕的情况下重试，并在下载卡片上加以标注。

## 反馈

欢迎在本仓库提交拉取请求。如果原版也出现相同问题，请前往[原项目的问题跟踪页](https://github.com/Magerko/universal-media-downloader/issues)。分享日志前请移除私人链接、Cookie 和令牌。

## 作者

本版本由 [@smilekritik](https://github.com/smilekritik) 维护。

**Magerko** · [Telegram](https://t.me/magerdev1) · 支持项目：[DonatePay](https://donatepay.eu/don/34347) · [乌克兰格里夫纳](https://donatello.to/magerdev1)

感谢所有贡献想法和翻译的人：Iliya Glazunov、Sagah123、iShawyha、Elerphore。

## 许可证

MIT，详见 [LICENSE](LICENSE)。
