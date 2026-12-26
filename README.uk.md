# Universal Media Downloader

<p align="center">
  <img src="assets/icon.png" alt="Logo" width="128" height="128">
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.ru.md">Русский</a> ·
  <b>Українська</b> ·
  <a href="README.zh.md">简体中文</a>
</p>

<p align="center">
  Програма для завантаження відео, аудіо та обкладинок на основі yt-dlp і PyQt6.
</p>

## Що додано в цій версії

[smilekritik](https://github.com/smilekritik) розвиває цю версію на основі [Universal Media Downloader від Magerko](https://github.com/Magerko/universal-media-downloader).

- **Вибір перед завантаженням.** На головному екрані виберіть відео, аудіо, обкладинку та субтитри. У списку форматів порівнюйте роздільність, частоту кадрів, кодеки, мови, бітрейт і приблизний розмір файлу.
- **Фільми та серіали у Windows.** На підтримуваних сторінках KinoSave і Yummy Anime можна вибрати плеєр, озвучення, серію або весь сезон. Для сезону створюється окрема папка.
- **Запасний плеєр.** Після збою програма шукає ту саму серію з тією самою доріжкою в межах заданої якості. Для обмеження до 1080p підійде й 720p. Останні результати можна переглянути в налаштуваннях.
- **Три режими Coub.** Збережіть один прохід, повтор відео до кінця звуку або обидві версії за одне завантаження.
- **Історія та обліковий запис.** Перемикайтеся між таблицею та картками, переглядайте визначені параметри доріжок і підключайте профіль браузера або cookies.txt за допомогою покрокового налаштування.

## Версія для Windows

**[Завантажити останню версію для Windows x64](https://github.com/smilekritik/universal-media-downloader/releases/latest)**. Виберіть інсталятор із закінченням `-setup.exe` або розпакуйте весь ZIP і запустіть `UniversalMediaDownloader.exe`. Обидві збірки містять FFmpeg. Починаючи з 1.3.0, готова програма перевіряє оновлення в цьому форку. Програма встановлюється в окрему папку. Налаштування та історія спільні з оригіналом, тому перед запуском закрийте іншу версію.

Для автоматичного вибору плеєра потрібен Microsoft Edge WebView2 Runtime. Доступність залежить від сторінки та озвучення. Відео з DRM і потоки, які вимагають окремого входу, можуть бути недоступні.

## Можливості

- Завантажуйте з YouTube, TikTok, Instagram, VK, RuTube, Twitch, Kick та інших сайтів, які підтримує yt-dlp.
- Додавайте списки відтворення, перетягуйте посилання й файли `.txt`, обрізайте відео за часом та обмежуйте швидкість паралельних завантажень.
- Зберігайте оригінальний звук або конвертуйте в MP3 з бітрейтом 128, 192 чи 320 кбіт/с.
- Вибирайте світлу або темну тему. Інтерфейс доступний українською, англійською, російською, спрощеною китайською, французькою та іспанською.

## Запуск із вихідного коду

Потрібен Python 3.10+.

```bash
git clone https://github.com/smilekritik/universal-media-downloader.git
cd universal-media-downloader
```

Для плеєра Windows x64 виконайте команду в корені проєкту перед запуском або збіркою через PyInstaller. Скрипт завантажить фіксовану версію Microsoft.Web.WebView2 з NuGet, перевірить SHA-256 і збере плеєр у `vendor/player`. Резервний варіант на Qt WebEngine має обмежені можливості відтворення.

```powershell
powershell.exe -NoProfile -File tools/build-player.ps1
```

З [uv](https://docs.astral.sh/uv/#installation):

```bash
uv run main.py
```

Або з pip:

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Тести: `pip install pytest` і `python -m pytest`.

### FFmpeg

FFmpeg об'єднує відео й аудіо, конвертує формати та видобуває звук. У релізі для Windows він уже є. Під час запуску з вихідного коду застосунок бере перший знайдений: поруч із застосунком (`ffmpeg/`, `assets/ffmpeg/bin/`), потім із `PATH`. Бінарні файли FFmpeg у репозиторії не зберігаються: їх завантажує складальний workflow. Без FFmpeg застосунок усе одно запускається й завантажує файли, яким не потрібне об'єднання.

```powershell
winget install FFmpeg          # Windows
```
```bash
brew install ffmpeg            # macOS
sudo apt install ffmpeg        # Debian/Ubuntu
sudo dnf install ffmpeg        # Fedora
sudo pacman -S ffmpeg          # Arch
```

**macOS: «FFmpeg не знайдено», хоча він установлений.** Застосунки, запущені не з термінала, не завжди отримують `PATH`, який налаштовує Homebrew. Запустіть застосунок із термінала або покладіть бінарний файл поруч із проєктом:

```bash
mkdir -p assets/ffmpeg/bin
cp "$(which ffmpeg)" assets/ffmpeg/bin/ffmpeg
chmod +x assets/ffmpeg/bin/ffmpeg
```

### Deno (для YouTube)

YouTube видає частину форматів лише програмам, які вміють виконувати JavaScript. Без Deno завантаження працює, але в списку якостей можуть бракувати найвищих роздільностей. Вкладка «Про програму» показує, чи знайдено Deno, і пропонує команду встановлення.

```powershell
irm https://deno.land/install.ps1 | iex      # Windows
```
```bash
curl -fsSL https://deno.land/install.sh | sh  # macOS / Linux
```

Під час запуску з вихідного коду кнопка «Перевірити оновлення» на вкладці «Про програму» може оновити сам yt-dlp через pip.

## Використання

1. Виберіть відео, аудіо чи обкладинку та вставте посилання. Для запуску натисніть Enter або додайте завдання до черги.
2. У списку форматів виберіть відео та звукову доріжку. Знак ≈ позначає приблизний розмір. Для обкладинки можна вибрати роздільність.
3. Для фільму чи серіалу виберіть озвучення або серію. Плеєр також можна відкрити вручну.

## Знімки екрана

![Вибір відео й аудіо на прикладі тестових форматів](screenshots/formats-en.png)

![Завантаження з обмеженням до 1080p](screenshots/downloads-en.png)

## Структура проєкту

```
├── app/                    # код застосунку
│   ├── main_window.py      # головне вікно
│   ├── download_manager.py # черга завантажень
│   ├── download_task.py    # модель завдання
│   ├── threads.py          # воркери (відомості, завантаження, обкладинки)
│   ├── ydl_options.py      # параметри yt-dlp з налаштувань
│   ├── settings_tab.py     # сторінка налаштувань
│   ├── history_tab.py      # сторінка історії
│   ├── update_checker.py   # перевірка yt-dlp і релізів застосунку
│   ├── translation.py      # локалізація
│   └── version.py          # версія застосунку
├── assets/                 # іконки, логотипи та переклади (en, ru, uk, zh, fr, es)
├── tools/                  # WebView2 (Windows x64)
├── tests/                  # pytest
├── main.py                 # точка входу
├── requirements.txt        # залежності Python
└── UniversalMediaDownloader.spec, installer.iss  # збірка для Windows (див. .github/workflows)
```

## Відомі проблеми

**YouTube не працює, помилка «Signature solving failed».** Для YouTube yt-dlp потрібен рушій JavaScript. Установіть Deno (див. вище) і перезапустіть застосунок.

**Відео з VK не завантажується через субтитри.** Деякі формати субтитрів VK yt-dlp зберегти не може ([yt-dlp#17321](https://github.com/yt-dlp/yt-dlp/issues/17321)). Тоді застосунок повторює завантаження без субтитрів і позначає картку.

## Зворотний зв'язок

Пропонуйте зміни до цієї версії через pull request у цьому репозиторії. Про помилки, які відтворюються в оригіналі, повідомляйте [автору проєкту](https://github.com/Magerko/universal-media-downloader/issues). Перед надсиланням вилучіть із журналів приватні посилання, cookies і токени.

## Автор

Цю версію підтримує [@smilekritik](https://github.com/smilekritik).

**Magerko** · [Telegram](https://t.me/magerdev1) · Підтримати проєкт: [DonatePay](https://donatepay.eu/don/34347) · [у гривнях](https://donatello.to/magerdev1)

Дякуємо всім, хто вніс ідеї та переклади: Iliya Glazunov, Sagah123, iShawyha, Elerphore.

## Ліцензія

MIT, див. [LICENSE](LICENSE).
