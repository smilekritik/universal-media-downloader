// Isolated Windows playback window. Output is limited to stream checks and confirmed selections.
using System;
using System.Linq;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed partial class Player : Form
{
    readonly WebView2 web = new WebView2 { Dock = DockStyle.Fill };
    readonly List<Media> streams = new List<Media>();
    Media selection;
    bool sourceMenuOpen;
    Media Selected {
        get { return selection; }
        set {
            selection = value;
            download.Enabled = choose.Enabled = !collecting && !probing && value != null;
            sourceButton.Invalidate();
        }
    }
    readonly Dictionary<string,string> config;
    readonly HashSet<string> seen = new HashSet<string>();
    readonly JavaScriptSerializer json = new JavaScriptSerializer();
    Button choose;
    Button download;
    Label hint;
    int generation;
    bool closed;
    bool manualSelection;
    bool probing;
    int checkId;
    bool rejected;
    DateTime waitingSince;
    readonly Dictionary<string,Media> masters = new Dictionary<string,Media>();

    sealed class Media {
        public string url;
        public Dictionary<string,string> headers;
        public string label;
        public string title;
        public int seconds;
        public int playbackWidth;
        public int playbackHeight;
        internal int selectedLevel;
        public int episode;
        public int season;
        public bool wholeSeason;
        public int heightLimit;
        public string provider,playerKind;
        public string[] remaining;
        public bool movie;
        internal int[] heights = new int[0];
        internal bool hasAudioMenu;
        public string voice;
        public int bestHeight;
        public bool quickDownload;
        public bool multiQuality;
        public bool hls;
        public int priority;
        public override string ToString() { return label; }
    }

    // Only interact with the public quality controls on a playing, full-size video.
    // Re-evaluate on a source change, but never repeatedly select a failed variant.
    const string QualityScript = @"(() => {
        if (innerWidth < 460 || innerHeight < 240) return null;
        const video = Array.from(document.querySelectorAll('video'))
            .find(v => v.videoHeight && !v.paused && v.duration > 120 && v.offsetWidth >= 240);
        if (!video) return null;
        const kodik = document.querySelector('.fp-quality');
        const options = kodik ? document.querySelectorAll('.fp-quality-dropdown [role=button][data-quality]')
                              : document.querySelectorAll('button.allplay__control');
        const quality = b => kodik ? b.dataset.quality : b.textContent.trim();
        const list = Array.from(options).filter(b => !b.disabled && /^[0-9]{3,4}(p|$)/.test(quality(b)));
        if (!list.length) {
            if (kodik && !kodik.dataset.umdMenuOpened) {
                kodik.dataset.umdMenuOpened = 'true';
                kodik.click();
            }
            return null;
        }
        const heights = list.map(b=>parseInt(quality(b)));
        const cap = __CAP__;
        const top = list.sort((a,b) => parseInt(quality(b))-parseInt(quality(a)))
                        .find(b=>!cap||parseInt(quality(b))<=cap);
        if(!top)return {heights,host:location.hostname};
        const max = parseInt(quality(top));
        const selected = kodik ? parseInt(kodik.querySelector('[data-quality].current')?.dataset.quality) :
            parseInt((document.querySelector('.allplay__control--forward')?.innerText || '').replace(/[^0-9]/g,''));
        if (selected !== max && video.videoHeight !== max && top.getAttribute('aria-checked') !== 'true'
            && !top.classList.contains('current') && top.dataset.umdRequested !== String(max)) {
            top.dataset.umdRequested = String(max);
            top.click();
        }
        return {size:[max,video.videoWidth,video.videoHeight,Math.round(video.duration)],heights,host:location.hostname};
    })()";

    sealed class Playback {
        public int[] size { get; set; }
        public int[] heights { get; set; }
        public string host { get; set; }
    }

    readonly List<CoreWebView2Frame> frames = new List<CoreWebView2Frame>();
    readonly Timer qualityTimer = new Timer { Interval = 950 };
    Button maximum;
    bool highest=true;
    bool checking;
    async void CheckQuality(object sender, EventArgs args) {
        if (closed || checking || probing || rejected) return;
        if (!collecting && streams.Count == 0 && (DateTime.UtcNow - waitingSince).TotalSeconds > 40)
            hint.Text = config["player_no_stream"];
        frames.RemoveAll(frame => frame.IsDestroyed() != 0);
        if (!highest && !collecting) return;
        checking = true;
        try {
            foreach(var frame in frames.ToArray()) {
                try {
                    if (closed || (!highest && !collecting)) return;
                    if (frame.IsDestroyed()!=0) continue;
                    int cap=collecting||automatic?heightLimit:0;
                    var result = await frame.ExecuteScriptAsync(QualityScript.Replace("__CAP__",cap.ToString()));
                    if (closed || result == "null" || (!highest && !collecting)) continue;
                    var playing = json.Deserialize<Playback>(result);
                    if (playing == null)continue;
                    if(playing.heights!=null)playerHeights[playing.host]=playing.heights;
                    if (playing.size == null || playing.size.Length != 4) continue;
                    var state = playing.size;
                    // A cinema release can be 1920 × 804 under the player's 1080p
                    // option. Verify the decoded width and a matching new master.
                    bool cropped=state[2]>0&&state[2]<state[0]&&state[1]==(int)Math.Round(state[0]*16.0/9)
                        && streams.Any(m=>Belongs(m,playing.host)&&m.priority==2&&m.heights.Contains(state[2]));
                    if (state[2] == state[0] || cropped) {
                        maximum.Text = config["player_max"] + "   " + state[1] + " × " + state[2];
                        for (int i=0; i<streams.Count; i++) {
                            var item = (Media)streams[i];
                            string source;
                            Uri origin;
                            if (!item.headers.TryGetValue("Referer",out source) ||
                                !Uri.TryCreate(source,UriKind.Absolute,out origin) || origin.Host != playing.host ||
                                item.priority!=1 || item.seconds == 0 || Math.Abs(item.seconds - state[3]) > 1) continue;
                            if (!item.label.Contains(" × ")) {
                                item.selectedLevel = state[0];
                                item.playbackWidth = state[1];
                                item.playbackHeight = state[2];
                                item.label = state[1] + " × " + state[2] + "   ·   " + item.label;
                                sourceButton.Invalidate();
                                if (!manualSelection && !sourceMenuOpen && !masters.ContainsKey(item.url))
                                    Selected = item;
                            }
                            break;
                        }
                    }
                    break;
                } catch (Exception) { /* An iframe may have navigated or been removed. */ }
            }
        } finally { checking = false; }
    }


    Player(Dictionary<string,string> options) {
        config = options;
        bool light = config["theme"] == "light";
        BackColor = light ? Color.WhiteSmoke : Color.FromArgb(25,27,32);
        ForeColor = light ? Color.Black : Color.WhiteSmoke;
        Font = new Font("Segoe UI", 10);
        Text = config["player_button"] + "   ·   " + new Uri(config["url"]).Host;
        StartPosition = FormStartPosition.CenterScreen;
        MinimumSize = new Size(800, 540);
        var work = Screen.FromPoint(Cursor.Position).WorkingArea;
        Size = new Size(Math.Min(1160, work.Width - 24), Math.Min(900, work.Height - 32));
        BuildBar(light);
        requestSeries=config.ContainsKey("requestSeries") && config["requestSeries"]=="1";
        seriesTimer.Tick += DetectSeries;
        seriesTimer.Start();
        automatic=requestSeries;
        LoadRoutes();
        if(automatic){
            ShowInTaskbar=false;
            Opacity=0;
            Shown+=delegate {BeginScan();};
        }
        Shown += Start;
        FormClosing += delegate { closed = true; if(scan!=null)scan.Close(); qualityTimer.Dispose(); seriesTimer.Dispose(); };
    }

    async void ConfirmStream(object sender, EventArgs args) {
        var selected = Selected;
        if (selected == null || probing || collecting) return;
        selected.quickDownload = sender == download;
        var payload = json.Serialize(selected);
        if (config.ContainsKey("player_testing") && selected.hls) {
            int current = generation;
            probing = true;
            sourceButton.Enabled = download.Enabled = choose.Enabled = false;
            seriesButton.Enabled = false;
            hint.Text = config["player_testing"];
            string reply = await Probe(payload, current);
            if (closed) return;
            probing = false;
            seriesButton.Enabled = true;
            sourceButton.Enabled = true;
            download.Enabled = choose.Enabled = Selected!=null;
            if (current != generation) return;
            if (IsDenied(reply)) {
                ResetStreams();
                rejected = true;
                hint.Text = DenialMessage(reply);
                return;
            }
            if (reply != "OK") { Close(); return; }
        }
        Console.WriteLine(payload);
        Close();
    }

    static bool IsDenied(string reply) {
        return reply=="401" || reply=="403" || reply=="FRAGMENT_401" || reply=="FRAGMENT_403";
    }

    string DenialMessage(string reply) {
        if(reply.StartsWith("FRAGMENT_"))
            return config["fragment_refused"].Replace("{code}",reply.Substring(9));
        return config["player_refused"].Replace("{code}",reply);
    }

    async System.Threading.Tasks.Task<string> Probe(string payload, int current) {
            // WebView subprocesses can inherit stdin on Windows. Use a unique,
            // one-shot result file in this window's temporary directory.
            string id = (++checkId).ToString(CultureInfo.InvariantCulture);
            string result = Path.Combine(config["profile"], "check-" + id);
            Console.WriteLine("CHECK " + id + " " + payload);
            for (int i=0; !closed && current == generation && !File.Exists(result) && i<240; i++)
                await System.Threading.Tasks.Task.Delay(100);
            string reply = collecting ? "FAILED" : "OK";
            try {
                if (File.Exists(result)) {
                    reply = File.ReadAllText(result);
                    File.Delete(result);
                }
            } catch (IOException) { /* The download can still report its own error. */ }
            return reply;
    }

    void ResetStreams() {
        generation++;
        rejected = false;
        waitingSince = DateTime.UtcNow;
        seen.Clear();
        manualSelection = false;
        masters.Clear();
        playerHeights.Clear();
        streams.Clear();
        Selected = null;
        if(!collecting)hint.Text = DefaultHint;
        sourceButton.Invalidate();
        maximum.Text = config["player_max"];
    }

    static bool Http(string url) {
        Uri u;
        return Uri.TryCreate(url, UriKind.Absolute, out u) && (u.Scheme=="http" || u.Scheme=="https")
            && u.UserInfo.Length == 0;
    }

    void ObserveFrame(CoreWebView2Frame frame) {
        frames.Add(frame);
        frame.FrameCreated += (s,e) => ObserveFrame(e.Frame);
    }

    static string ExtensionPath(string id) {
        var root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "UniversalMediaDownloader", "PlayerExtensions", id);
        if (!Directory.Exists(root)) return null;
        string result = null;
        Version latest = new Version(0,0), version;
        foreach (var folder in Directory.GetDirectories(root)) {
            if (Version.TryParse(Path.GetFileName(folder).Split('_')[0], out version) && version > latest &&
                    File.Exists(Path.Combine(folder,"manifest.json"))) {
                result = folder;
                latest = version;
            }
        }
        return result;
    }

    async System.Threading.Tasks.Task LoadBlocker(CoreWebView2 core, string id, string name) {
        try {
            var folder = ExtensionPath(id);
            if (folder == null) return;
            var extension = await core.Profile.AddBrowserExtensionAsync(folder);
            if (closed) return;
            if (extension.Id != id || !extension.IsEnabled) {
                await extension.RemoveAsync();
                return;
            }
            Text += "   ·   " + name;
        } catch (Exception) {
            // An unavailable extension should not prevent opening a page.
        }
    }

    async void Start(object sender, EventArgs args) {
        try {
            var envOptions = new CoreWebView2EnvironmentOptions { AreBrowserExtensionsEnabled = true };
            var env = await CoreWebView2Environment.CreateAsync(null, config["profile"], envOptions);
            var options = env.CreateCoreWebView2ControllerOptions();
            // InPrivate suppresses extension rules even when IsEnabled reports true.
            // The parent owns a unique temporary user data folder for this window.
            options.IsInPrivateModeEnabled = ExtensionPath("gighmmpiobklfepjocnamgkkbiglidom") == null &&
                ExtensionPath("bgnkhhnnamicmpeenaelnjfhikgbkllg") == null;
            await web.EnsureCoreWebView2Async(env, options);
            if (closed) return;
            var core = web.CoreWebView2;
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = false;
            core.NewWindowRequested += (s,e) => e.Handled = true;
            core.DownloadStarting += (s,e) => e.Cancel = true;
            core.PermissionRequested += (s,e) => e.State = CoreWebView2PermissionState.Deny;
            core.LaunchingExternalUriScheme += (s,e) => e.Cancel = true;
            core.NavigationStarting += (s,e) => {
                if (!Http(e.Uri)) e.Cancel = true;
                else {
                    catalogue = null;
                    seriesButton.Visible = false;
                    ResetStreams();
                }
            };
            core.FrameCreated += (s,e) => ObserveFrame(e.Frame);
            qualityTimer.Tick += CheckQuality;
            qualityTimer.Start();
            core.WebResourceResponseReceived += OnResponse;
            if (!core.Profile.IsInPrivateModeEnabled) {
                core.Settings.AreDefaultScriptDialogsEnabled = false;
                var blockers = System.Threading.Tasks.Task.WhenAll(
                    LoadBlocker(core, "bgnkhhnnamicmpeenaelnjfhikgbkllg", "AdGuard"),
                    LoadBlocker(core, "gighmmpiobklfepjocnamgkkbiglidom", "AdBlock"));
                await System.Threading.Tasks.Task.WhenAny(blockers, System.Threading.Tasks.Task.Delay(4500));
                if (closed) return;
                core.Settings.AreDefaultScriptDialogsEnabled = true;
            }
            if (closed) return;
            if(automatic){
                core.IsMuted=true;
                core.Settings.AreDefaultScriptDialogsEnabled=false;
                core.NavigationCompleted+=(s,e)=>{
                    if(!automatic||scan==null||!requestSeries)return;
                    if(e.IsSuccess){if(detectedPlayer==""){scanTitle.Text=config[MoviePage?"series_progress":"scan_players"];scanStatus.Text="";}}
                    else ScanFailed(e.WebErrorStatus.ToString());
                };
            }
            core.Navigate(config["url"]);
        } catch (Exception) {
            if (!closed) { Environment.ExitCode = 2; Close(); }
        }
    }

    static bool HostMatches(string host, string suffix) {
        return host == suffix || host.EndsWith("." + suffix, StringComparison.OrdinalIgnoreCase);
    }

    async void OnResponse(object sender, CoreWebView2WebResourceResponseReceivedEventArgs e) {
        try {
            if (closed || seen.Count >= 100 || e.Request.Method != "GET" ||
                (e.Response.StatusCode != 200 && e.Response.StatusCode != 206)) return;
            string url = e.Request.Uri;
            if (!Http(url)) return;
            var uri = new Uri(url);
            string path = uri.AbsolutePath.ToLowerInvariant();
            string mime = e.Response.Headers.Contains("Content-Type") ?
                e.Response.Headers.GetHeader("Content-Type").ToLowerInvariant() : "";
            bool hls = path.EndsWith(".m3u8") || mime.Contains("mpegurl");
            bool dash = path.EndsWith(".mpd") || mime.Contains("dash+xml");
            // Some CDNs use extensionless URLs. Distinguish whole files from
            // the small MP4 initialization and media fragments of HLS/DASH.
            if (Regex.IsMatch(path, @"\.(?:m4s|cmfv|cmfa|ts)$|(?:^|/)(?:init|seg(?:ment)?[-_]?\d+)[^/]*\.mp4$")) return;
            long length = 0;
            var headers = e.Response.Headers;
            if (headers.Contains("Content-Range")) {
                string range = headers.GetHeader("Content-Range");
                Int64.TryParse(range.Substring(range.LastIndexOf('/') + 1), out length);
            } else if (headers.Contains("Content-Length"))
                Int64.TryParse(headers.GetHeader("Content-Length"), out length);
            bool direct = !hls && !dash && (path.EndsWith(".mp4") || path.EndsWith(".webm") ||
                (length >= 8*1024*1024 && (mime.StartsWith("video/mp4") || mime.StartsWith("video/webm"))));
            if (!(hls || dash || direct) || mime.Contains("text/html") ||
                HostMatches(uri.Host, "adlook.tv") || HostMatches(uri.Host, "servetraff.com") ||
                HostMatches(uri.Host, "adnxs-simple.com")) return;
            if (HostMatches(new Uri(config["url"]).Host, "yummyani.me") &&
                (HostMatches(uri.Host,"rutube.ru") || HostMatches(uri.Host,"rtbcdn.ru"))) return;
            if (!seen.Add(url)) return;
            int current = generation;
            var item = new Media { url = url, hls = hls, headers = new Dictionary<string,string>(),
                title = web.CoreWebView2.DocumentTitle, priority = direct ? 0 : 1 };
            foreach (string key in new [] { "Origin", "Referer", "User-Agent" })
                if (e.Request.Headers.Contains(key)) item.headers[key] = e.Request.Headers.GetHeader(key);
            string type = hls ? "HLS" : dash ? "DASH" : (path.EndsWith(".webm") || mime.StartsWith("video/webm")) ? "WebM" : "MP4";
            if (hls) {
                using (var stream = await e.Response.GetContentAsync()) {
                    if (stream == null) return;
                    using (var reader = new StreamReader(stream)) {
                        var buffer = new char[1024*1024];
                        int n = await reader.ReadBlockAsync(buffer,0,buffer.Length);
                        string body = new string(buffer,0,n);
                        if (closed || current != generation) return;
                        if (!body.TrimStart().StartsWith("#EXTM3U")) return;
                        if (body.Contains("#EXT-X-STREAM-INF:")) {
                            item.priority = 2;
                            // Separate audio groups require an explicit track mapping.
                            item.hasAudioMenu = Regex.IsMatch(body, @"#EXT-X-MEDIA:[^\r\n]*TYPE=AUDIO");
                            // Link only explicit variant URLs to this master. Another
                            // player or a different dub may use the same CDN.
                            foreach (Match m in Regex.Matches(body, @"#EXT-X-STREAM-INF:[^\n]*\n([^#\r\n]+)")) {
                                Uri variant;
                                if (Uri.TryCreate(uri,m.Groups[1].Value.Trim(),out variant) && masters.Count < 512)
                                    masters[variant.AbsoluteUri] = item;
                            }
                            var heights = new List<string>();
                            var resolutions = new HashSet<int>();
                            foreach (Match r in Regex.Matches(body, @"RESOLUTION=(\d+)x(\d+)")) {
                                int h;
                                if (Int32.TryParse(r.Groups[2].Value, out h) && h>0 && h<=32768) {
                                    item.bestHeight = Math.Max(item.bestHeight,h);
                                    resolutions.Add(h);
                                }
                                string height = r.Groups[2].Value+"p";
                                if (!heights.Contains(height) && heights.Count < 6) heights.Add(height);
                            }
                            item.heights = new List<int>(resolutions).ToArray();
                            item.multiQuality = heights.Count > 1;
                            type += " · " + (heights.Count == 0 ? config["player_master"] :
                                String.Join(" / ", heights));
                        } else if (body.Contains("#EXT-X-ENDLIST")) {
                            double duration = 0, seconds;
                            foreach (Match match in Regex.Matches(body, @"#EXTINF:([0-9.]+)"))
                                if (Double.TryParse(match.Groups[1].Value,NumberStyles.Float,
                                        CultureInfo.InvariantCulture,out seconds)) duration += seconds;
                            item.seconds = (int)Math.Round(duration);
                        }
                    }
                }
            }
            if (closed || current != generation) return;
            string durationText = item.seconds > 0 ? TimeSpan.FromSeconds(item.seconds).ToString() + "   ·   " : "";
            item.label = durationText + type + "   ·   " + uri.Host + "   ·   " + DateTime.Now.ToString("HH:mm:ss");
            var previous = Selected;
            if (item.seconds > 120 || item.priority == 2) rejected = false;
            if (!probing && !rejected && !collecting) hint.Text = DefaultHint;
            int index=0;
            while(index < streams.Count && ((Media)streams[index]).priority > item.priority) index++;
            streams.Insert(index,item);
            sourceButton.Invalidate();
            if ((!highest && !collecting) || manualSelection || sourceMenuOpen) return;
            // A long variant requested by the player identifies its master even if
            // the player is currently using a low adaptive rendition.
            Media master;
            if (item.seconds > 120) {
                if (masters.TryGetValue(uri.AbsoluteUri, out master))
                    Selected = master;
                else if (previous == null) {
                    // CDN redirects can change the variant host. Suggest a single
                    // multi-resolution master from this frame, never an arbitrary ad.
                    string source, other;
                    Media candidate = null;
                    if (!item.headers.TryGetValue("Referer", out source)) return;
                    foreach (object row in streams) {
                        var entry = row as Media;
                        if (entry == null || !entry.multiQuality ||
                            !entry.headers.TryGetValue("Referer", out other) || other != source) continue;
                        if (candidate != null) return;
                        candidate = entry;
                    }
                    if (candidate != null) Selected = candidate;
                }
            } else if (item.priority == 2) {
                Selected = null;
                foreach (object row in streams) {
                    var variant = row as Media;
                    if (variant != null && variant.seconds > 120 &&
                        masters.TryGetValue(new Uri(variant.url).AbsoluteUri, out master) && master == item) {
                        Selected = item;
                        break;
                    }
                }
            }
        } catch (Exception) {
            // A navigation can cancel an in-flight response. Keep observing the new page.
        }
    }

    [STAThread]
    static int Main() {
        Console.SetIn(new StreamReader(Console.OpenStandardInput(), Encoding.UTF8));
        Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true });
        Console.SetError(new StreamWriter(Console.OpenStandardError(), new UTF8Encoding(false)) { AutoFlush = true });
        string input = Console.ReadLine();
        if (String.IsNullOrEmpty(input)) return 2;
        var config = new JavaScriptSerializer().Deserialize<Dictionary<string,string>>(input);
        if (!Http(config["url"])) return 2;
        Application.EnableVisualStyles();
        using (var form = new Player(config)) Application.Run(form);
        return Environment.ExitCode;
    }
}
