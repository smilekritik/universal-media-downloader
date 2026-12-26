# Universal Media Downloader

<p align="center">
  <img src="assets/icon.png" alt="Logo" width="128" height="128">
</p>

<p align="center">
  <b>English</b> ·
  <a href="README.ru.md">Русский</a> ·
  <a href="README.uk.md">Українська</a> ·
  <a href="README.zh.md">简体中文</a>
</p>

<p align="center">
  A desktop downloader for video, audio and thumbnails, built with yt-dlp and PyQt6.
</p>

## What’s new in this fork

[smilekritik](https://github.com/smilekritik) maintains this custom version of [Magerko’s Universal Media Downloader](https://github.com/Magerko/universal-media-downloader).

- **Choose before downloading.** Select video, audio or a thumbnail on the main screen. Open **Formats and sizes** for the available resolutions, codecs, frame rates, audio languages, bitrates and file size estimates. Pick subtitles next to the link.
- **Save a film, episode or season on Windows.** Supported KinoSave and Yummy Anime pages open a picker for players, dubs and episodes. A season goes into its own folder. A 1080p limit allows 720p when that is the best available option.
- **Retry another player.** For automatically selected downloads, the app looks for the same episode and audio track within your quality limit if a stream fails. Recent results influence player order. You can review them or turn off fallback in Settings.
- **Control Coub playback.** Save one pass by default, repeat the picture until the soundtrack ends, or save both versions from one download.
- **Manage downloads.** Review detected stream details on each item, switch history between a table and cards, and connect a browser profile or a cookies.txt file with a guided setup.

## Windows builds

**[Download the latest Windows x64 release](https://github.com/smilekritik/universal-media-downloader/releases/latest)**. Choose the setup EXE to install the app or extract the full ZIP and run `UniversalMediaDownloader.exe`. Both include FFmpeg. Starting with 1.3.0 the packaged app checks this fork for updates. The installer uses a separate folder from the original app. The two editions share settings and history, so close one before starting the other.

Automatic player selection needs Microsoft Edge WebView2 Runtime. Availability varies by page and track. DRM-protected video and streams that require a separate login may be unavailable.

## Features

- Download from YouTube, TikTok, Instagram, VK, RuTube, Twitch, Kick and other sites supported by yt-dlp.
- Queue playlists, drag links or `.txt` files into the app, trim by time and limit the speed of parallel downloads.
- Keep the original audio or convert it to MP3 at 128, 192 or 320 kbps.
- Choose light or dark mode and use the app in English, Russian, Ukrainian, Simplified Chinese, French or Spanish.

## Running from source

Requires Python 3.10+.

```bash
git clone https://github.com/smilekritik/universal-media-downloader.git
cd universal-media-downloader
```

For the Windows x64 player, run the following command from the project root before starting the app or packaging it with PyInstaller. It downloads the pinned Microsoft.Web.WebView2 SDK from NuGet, checks its SHA-256 and compiles the helper into `vendor/player`. Qt WebEngine provides a fallback with fewer playback features.

```powershell
powershell.exe -NoProfile -File tools/build-player.ps1
```

With [uv](https://docs.astral.sh/uv/#installation):

```bash
uv run main.py
```

Or with pip:

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Run the tests with `pip install pytest` and `python -m pytest`.

### FFmpeg

FFmpeg merges video and audio streams, converts formats and extracts audio. The Windows release already contains it. From source the app uses the first one it finds in this order: next to the app (`ffmpeg/`, `assets/ffmpeg/bin/`), then your `PATH`. The repository itself does not ship FFmpeg binaries; the release workflow downloads them at build time. Without FFmpeg the app still starts and downloads files that need no merging.

```powershell
winget install FFmpeg          # Windows
```
```bash
brew install ffmpeg            # macOS
sudo apt install ffmpeg        # Debian/Ubuntu
sudo dnf install ffmpeg        # Fedora
sudo pacman -S ffmpeg          # Arch
```

**macOS: "FFmpeg was not found" even though it is installed.** Apps started outside a terminal do not always inherit the `PATH` that Homebrew sets up. Start the app from a terminal, or copy the binary next to the project:

```bash
mkdir -p assets/ffmpeg/bin
cp "$(which ffmpeg)" assets/ffmpeg/bin/ffmpeg
chmod +x assets/ffmpeg/bin/ffmpeg
```

### Deno (for YouTube)

YouTube hands out some formats only to programs that can run JavaScript. Downloading works without Deno, but the quality list may lack the highest resolutions. The About tab shows whether Deno was found and offers the install command.

```powershell
irm https://deno.land/install.ps1 | iex      # Windows
```
```bash
curl -fsSL https://deno.land/install.sh | sh  # macOS / Linux
```

When running from source, "Check for updates" in the About tab can update yt-dlp itself through pip.

## Usage

1. Pick **Video**, **Audio** or **Thumbnail** and paste a link. Choose **Download** or press Enter to start, or use **Add to queue** to save it for later.
2. Open **Formats and sizes** to choose a video and a separate audio track. An approximate size is marked with ≈. For an image, choose a thumbnail size.
3. On a supported film or series page, choose the audio track or episode. Use **Open player** for manual selection. You can also drop links or a text file onto the window.

## Screenshots

![Video and audio choices with sample formats](screenshots/formats-en.png)

![Downloads with a 1080p limit](screenshots/downloads-en.png)

## Project layout

```
├── app/                    # application code
│   ├── main_window.py      # main window
│   ├── download_manager.py # download queue
│   ├── download_task.py    # task model
│   ├── threads.py          # workers (info, download, thumbnails)
│   ├── ydl_options.py      # yt-dlp options built from settings
│   ├── settings_tab.py     # settings page
│   ├── history_tab.py      # history page
│   ├── update_checker.py   # yt-dlp and app release checks
│   ├── translation.py      # localization
│   └── version.py          # the app version
├── assets/                 # icons, logos and the translations (en, ru, uk, zh, fr, es)
├── tools/                  # WebView2 (Windows x64)
├── tests/                  # pytest
├── main.py                 # entry point
├── requirements.txt        # Python dependencies
└── UniversalMediaDownloader.spec, installer.iss  # Windows build (see .github/workflows)
```

## Known issues

**YouTube fails with "Signature solving failed".** yt-dlp needs a JavaScript runtime for YouTube. Install Deno (see above) and restart the app.

**A VK video fails because of subtitles.** Some VK subtitle formats cannot be saved by yt-dlp ([yt-dlp#17321](https://github.com/yt-dlp/yt-dlp/issues/17321)). The app then retries without subtitles and marks the download with a note.

## Feedback

For changes specific to this fork, use a pull request here. For a problem you can reproduce in the original app, see the [upstream issue tracker](https://github.com/Magerko/universal-media-downloader/issues). Remove private links, cookies and tokens from logs before sharing them.

## Author

Custom version maintained by [@smilekritik](https://github.com/smilekritik).

**Magerko** · [Telegram](https://t.me/magerdev1) · Support the project: [DonatePay](https://donatepay.eu/don/34347) · [in UAH](https://donatello.to/magerdev1)

Thanks to everyone who contributed ideas and translations: Iliya Glazunov, Sagah123, iShawyha, Elerphore.

## License

MIT, see [LICENSE](LICENSE).
