using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;

internal sealed partial class Player
{
    Form scan;
    Label scanTitle, scanStatus, scanNote, sourceNames;
    Panel gridHost, track, fill;
    Button manual, retryScan, submit, dismiss;
    BarButton dub,quality,checkLevels,provider;
    readonly int[] standardHeights={2160,1440,1080,720,480,360,240,144};
    int[] available=new int[0];
    Timer pulse;
    bool automatic, selectingVoice;
    int selectedEpisode;
    DateTime scanBegan;
    string detectedPlayer="";
    bool SeriesPage {get{return new Uri(config["url"]).AbsolutePath.StartsWith("/series/");}}
    bool MoviePage {get{return new Uri(config["url"]).AbsolutePath.StartsWith("/film/");}}
    string pageHost {get{return new Uri(config["url"]).Host;}}

    Label Caption(int x,int y,int width,int height, Color color) {
        var label=new Label{Location=new Point(x,y),Size=new Size(width,height),AutoEllipsis=true,
            ForeColor=color,UseMnemonic=false,TextAlign=ContentAlignment.MiddleLeft};
        scan.Controls.Add(label);
        return label;
    }

    void BeginScan() {
        if(scan!=null)return;
        scan=new Form{ClientSize=new Size(504,238),Text=MoviePage?config["series_progress"]:config["series_button"],BackColor=BackColor,
            ForeColor=ForeColor,Font=Font,MaximizeBox=false,MinimizeBox=false,StartPosition=FormStartPosition.CenterScreen,
            FormBorderStyle=FormBorderStyle.FixedDialog};
        scan.FormClosed+=delegate {
            if(pulse!=null)pulse.Dispose();
            scan=null;
            if(!closed && (automatic||collecting))Close();
            else if(!closed){Enabled=true;Activate();}
        };
        Caption(22,14,456,22,muted).Text=pageHost;
        scanTitle=Caption(21,37,460,37,ForeColor);
        scanTitle.Font=new Font("Segoe UI Semibold",14);
        scanTitle.Text=config["scan_page"];
        scanStatus=Caption(22,81,456,42,muted);
        track=new Panel{BackColor=edge,Location=new Point(24,139),Size=new Size(456,4)};
        fill=new Panel{BackColor=accent,Size=new Size(95,4)};
        track.Controls.Add(fill);
        scan.Controls.Add(track);
        sourceNames=Caption(22,0,458,26,accent);
        scanNote=Caption(22,0,458,42,muted);
        gridHost=new Panel{Width=504,Location=new Point(0,157)};
        scan.Controls.Add(gridHost);
        dub=Choice(config["voice_label"],"",24,106,456);
        dub.IsList=true;
        dub.Click+=DubMenu;
        scan.Controls.Add(dub);
        string preferred;
        if(config.TryGetValue("heightLimit",out preferred))Int32.TryParse(preferred,out heightLimit);
        quality=Choice(config["video_quality"],"",24,0,222);
        quality.IsList=true;
        quality.Click+=delegate {QualityMenu();};
        checkLevels=Choice(config["quality_check"],config["quality_check"],254,0,226);
        checkLevels.Click+=CheckLevels;
        scan.Controls.Add(quality);
        scan.Controls.Add(checkLevels);
        provider=Choice(config["scan_sources"],"",24,0,456);
        provider.IsList=true;
        provider.Click+=ProviderMenu;
        scan.Controls.Add(provider);
        manual=Action("player_button",false);
        retryScan=Action("retry",false);
        submit=Action("download_now",true);
        dismiss=Action("cancel",false);
        foreach(var b in new[]{manual,retryScan,submit,dismiss}){
            b.Anchor=AnchorStyles.Top|AnchorStyles.Left;
            b.AutoSize=false;
            b.Size=new Size(TextRenderer.MeasureText(b.Text,b.Font).Width+32,40);
            scan.Controls.Add(b);
        }
        manual.Click+=async delegate {
            if(scan!=null && gridHost.Visible && catalogue!=null && catalogue.kind=="catalog" && selectedEpisode>0){
                manual.Enabled=false;
                await ReadSeries(null,new {episode=selectedEpisode,reveal=true});
                manual.Enabled=true;
            }
            if(!closed)ShowBrowser();
        };
        retryScan.Click+=delegate {
            if(collecting||selectingVoice)return;
            catalogue=null;
            detectedPlayer="";
            checkedTurbo=false;
            tvChecked=false;
            pagePlayers=new string[0];
            requestSeries=true;
            Waiting(config["scan_players"]);
            if(web.CoreWebView2!=null)web.CoreWebView2.Navigate(config["url"]);
        };
        submit.Click+=DownloadChosen;
        dismiss.Click+=delegate {scan.Close();};
        scan.CancelButton=dismiss;
        scan.Paint+=(s,e)=>{
            if(scan==null)return;
            int y=scan.ClientSize.Height-82;
            using(var p=new Pen(edge))e.Graphics.DrawLine(p,24,y,480,y);
        };
        pulse=new Timer{Interval=40};
        pulse.Tick+=delegate {
            if(scan==null)return;
            double elapsed=(DateTime.UtcNow-scanBegan).TotalSeconds;
            fill.Left=(int)((1-Math.Cos(elapsed*3))*180);
            if(!requestSeries)return;
            if(MoviePage && elapsed>42)ScanFailed(config["player_error"]);
            else if(elapsed>60)ScanFailed(config["scan_empty"]);
            else if(elapsed>20)scanStatus.Text=config["scan_timeout"];
        };
        Waiting(config["scan_page"]);
        if(!automatic)Enabled=false;
        if(resume==null)scan.Show();
    }

    void ResizeScan(int height) {
        var area=Screen.FromControl(scan).WorkingArea;
        int center=scan.Top+scan.Height/2;
        scan.ClientSize=new Size(504,height);
        if(scan.Visible)scan.Top=Math.Max(area.Top,Math.Min(center-scan.Height/2,area.Bottom-scan.Height));
        int y=height-61;
        dismiss.Location=new Point(24,y);
        manual.Location=new Point(480-manual.Width,y);
        retryScan.Location=new Point(manual.Left-8-retryScan.Width,y);
        submit.Location=new Point(480-submit.Width,y);
        scan.Invalidate();
    }

    void Waiting(string title) {
        if(scan==null)return;
        scanBegan=DateTime.UtcNow;
        scanTitle.Text=title;
        scanStatus.SetBounds(22,81,456,42);
        scanStatus.Text=title==config["scan_page"]?config["scan_players"]:"";
        provider.Visible=quality.Visible=checkLevels.Visible=false;
        sourceNames.Visible=scanNote.Visible=dub.Visible=submit.Visible=gridHost.Visible=retryScan.Visible=false;
        manual.Visible=!collecting && automatic;
        track.Visible=true;
        fill.SetBounds(0,0,95,4);
        pulse.Start();
        ResizeScan(252);
    }

    void ShowProgress(string text,int index=-1,int total=0) {
        if(scan==null)return;
        scanStatus.Text=text;
        if(index<0||total<2)return;
        pulse.Stop();
        fill.SetBounds(0,0,Math.Max(5,track.Width*index/total),4);
    }

    async Task DetectMoviePlayer() {
        if(!(MoviePage||SeriesPage)||!requestSeries||scan==null||detectedPlayer!="")return;
        try{
            // WatchKit identifies Alloha and Collaps by the visible player's origin.
            var raw=await web.CoreWebView2.ExecuteScriptAsync(@"(()=>{
                for(const frame of document.querySelectorAll('iframe')){
                    if(frame.offsetWidth<380||frame.offsetHeight<180||!frame.src)continue;
                    const host=new URL(frame.src,location.href).hostname;
                    if(host==='befriend.stravers.live')return 'Alloha';
                    if(/^(api\d*\.)?initem\.ws$/.test(host))return 'Collaps';
                    if(/^kodikplayer\.com$/.test(host))return 'Kodik';
                }
                return null;
            })()");
            if(closed||!requestSeries||scan==null||raw=="null")return;
            detectedPlayer=json.Deserialize<string>(raw);
            scanTitle.Text=detectedPlayer;
            scanStatus.Text=config["player_wait"];
        }catch(Exception){ /* A redirect can replace the document during detection. */ }
    }

    void ScanFailed(string reason) {
        if(resume!=null){if(!closed)Close();return;}
        if(scan==null)return;
        requestSeries=false;
        Waiting(collecting||MoviePage?config["series_progress"]:config["scan_empty"]);
        if((MoviePage||SeriesPage) && detectedPlayer!="")scanTitle.Text=detectedPlayer;
        pulse.Stop();
        track.Visible=false;
        scanStatus.Text=reason==scanTitle.Text?"":reason;
        scanStatus.Height=72;
        retryScan.Visible=manual.Visible=automatic;
    }

    void ShowBrowser() {
        automatic=requestSeries=false;
        if(scan!=null)scan.Close();
        if(web.CoreWebView2!=null){
            web.CoreWebView2.IsMuted=false;
            web.CoreWebView2.Settings.AreDefaultScriptDialogsEnabled=true;
        }
        ShowInTaskbar=true;
        Opacity=1;
        Activate();
    }

    async void ChooseSeries(object sender,EventArgs args) {
        if(catalogue==null||closed||collecting||probing||selectingVoice)return;
        var plan=catalogue;
        if(scan==null)BeginScan();
        selectingVoice=true;
        try{
            Waiting(config["scan_dubs"]);
            manual.Visible=false;
            if(plan.kind=="catalog"){
                var choices=await CatalogMenu(0,null);
                if(choices!=null && choices.voices.Any(v=>Same(v,plan.voice))){
                    plan.voices=choices.voices;
                    plan.labels=choices.labels;
                }
            }
            await ReadSources(plan);
            await ReadTvPlayers(plan);
            if(!closed && scan!=null)ShowChoices(plan);
        }catch(Exception){ScanFailed(config["scan_dub_missing"]);}
        finally{selectingVoice=false;}
    }

    void ShowChoices(Series plan,bool wholeSeason=false) {
        catalogue=plan;
        pulse.Stop();
        scan.Text=MoviePage?config["choose_movie"]:config["series_button"];
        scan.SuspendLayout();
        track.Visible=manual.Visible=retryScan.Visible=false;
        string title=plan.title;
        if(String.IsNullOrWhiteSpace(title))title=web.CoreWebView2.DocumentTitle;
        if(HostMatches(pageHost,"yummyanime.tv")&&!String.IsNullOrEmpty(title)){
            int suffix=title.IndexOf(" смотреть ",StringComparison.OrdinalIgnoreCase);
            if(suffix>0)title=title.Substring(0,suffix);
        }
        scanTitle.Text=String.IsNullOrWhiteSpace(title)?config["series_button"]:title;
        scanStatus.SetBounds(22,77,456,25);
        var voices=plan.voices.Where(v=>!String.IsNullOrWhiteSpace(v)).Distinct().ToArray();
        int subCount=voices.Count(IsSubtitle);
        scanStatus.Text=config["dub_group"]+"  ·  "+(voices.Length-subCount);
        if(subCount>0)scanStatus.Text+="      "+config["subtitles_short"]+"  ·  "+subCount;
        dub.Text=plan.voice;
        dub.IsList=voices.Length>1;
        dub.Enabled=submit.Enabled=true;
        dub.Visible=submit.Visible=gridHost.Visible=scanNote.Visible=true;
        int rows=Math.Min(4,(plan.episodes.Length+7)/8);
        gridHost.Height=MoviePage?0:rows*48+76;
        while(gridHost.Controls.Count>0)gridHost.Controls[0].Dispose();
        if(MoviePage){
            selectedEpisode=1;
            available=new int[0];
            submit.Text=config["download_now"];
        }else EpisodeGrid(gridHost,plan,rows,wholeSeason,n=>{
            selectedEpisode=n;
            available=new int[0];
            UpdateQuality();
            submit.Text=n==0?config["download_season"]:config["download_episode"].Replace("{n}",n.ToString());
            submit.Width=Math.Min(300,TextRenderer.MeasureText(submit.Text,submit.Font).Width+36);
            submit.Left=480-submit.Width;
            retryScan.Left=submit.Left-8-retryScan.Width;
        });
        bool catalog=plan.kind=="catalog";
        if(PagePlayer(plan)){
            plan.sources=pagePlayers;
            plan.source=plan.player;
        }
        var choices=Providers(plan);
        bool manualOnly=catalog && plan.sources!=null && choices.Length==0;
        if(catalog && plan.source==null)plan.source=choices.FirstOrDefault()??plan.player;
        provider.Visible=choices.Length>1;
        provider.Top=gridHost.Bottom+5;
        provider.Text=ProviderText(plan.source);
        sourceNames.Top=gridHost.Bottom+4;
        sourceNames.Visible=plan.sources!=null&&!provider.Visible;
        if(sourceNames.Visible){
            var names=plan.sources.Select((name,i)=>{
                string count=EpisodeCount(plan.sourceLabels,i);
                return count.Length==0?DisplayProvider(name):DisplayProvider(name)+" ("+count+")";
            });
            sourceNames.Text=config["scan_sources"]+"   ·   "+String.Join("   /   ",names);
        }
        quality.Top=checkLevels.Top=(provider.Visible?provider.Bottom:sourceNames.Visible?sourceNames.Bottom:gridHost.Bottom)+8;
        quality.Visible=checkLevels.Visible=!manualOnly;
        scanNote.Top=manualOnly?sourceNames.Bottom:quality.Bottom+3;
        UpdateQuality();
        if(catalog && plan.sources==null)scanNote.Text=config["scan_unknown"];
        if(manualOnly){
            scanNote.Text=config["scan_manual_only"];
            submit.Visible=false;
            manual.Visible=true;
        }
        retryScan.Visible=voices.Length==1 && automatic && !manualOnly;
        ResizeScan(scanNote.Bottom+94);
        if(voices.Length==1)retryScan.Left=submit.Left-8-retryScan.Width;
        scan.ResumeLayout(true);
        scan.Activate();
    }

    string ProviderText(string name){
        string note;
        return config["scan_sources"]+"   ·   "+DisplayProvider(name)+(name!=null&&notes.TryGetValue(name,out note)?"    /    "+note:"");
    }

    void ProviderMenu(object sender,EventArgs args){
        if(collecting||selectingVoice||catalogue==null)return;
        var plan=catalogue;
        var menu=OptionsMenu(provider.Width);
        foreach(string name in Providers(plan)){
            int index=Array.FindIndex(plan.sources,n=>Same(n,name));
            string count=EpisodeCount(plan.sourceLabels,index);
            string note;
            string label=count.Length==0?DisplayProvider(name):DisplayProvider(name)+"   ("+count+")";
            if(notes.TryGetValue(name,out note))label+="    ·    "+note;
            var item=Option(label,Same(name,plan.source));
            item.Click+=delegate {
                if(Same(name,plan.source))return;
                if(PagePlayer(plan)||RouteSite(plan)=="tv"){SwitchProvider(name);return;}
                plan.source=name;
                provider.Text=ProviderText(name);
                available=new int[0];
                UpdateQuality();
            };
            menu.Items.Add(item);
        }
        menu.Show(provider,new Point(0,provider.Height+4));
    }

    string LimitText(int limit){
        return limit==0?config["best_quality"]:"≤ "+limit+"p"+(limit==1080?"  ·  Full HD":limit==2160?"  ·  4K":"");
    }

    void UpdateQuality(){
        quality.Text=LimitText(heightLimit);
        scanNote.Text=available.Length==0?config["quality_unknown"]:
            (MoviePage?"":config["episode_label"]+" "+(selectedEpisode==0?catalogue.episodes[0]:selectedEpisode)+"   ·   ")+
            String.Join("   ",available.Select(n=>n+"p"));
    }

    void QualityMenu(){
        if(collecting||selectingVoice)return;
        var menu=OptionsMenu(quality.Width);
        var limits=available.Length==0||selectedEpisode==0?standardHeights.Union(available).OrderByDescending(h=>h):available.AsEnumerable();
        foreach(int n in new[]{0}.Concat(limits).Distinct()){
            var item=Option(LimitText(n),heightLimit==n);
            item.Click+=delegate {heightLimit=n; UpdateQuality();};
            menu.Items.Add(item);
        }
        menu.Show(quality,new Point(0,quality.Height+4));
    }

    async void CheckLevels(object sender,EventArgs args){
        if(collecting||selectingVoice||catalogue==null||closed)return;
        var plan=catalogue;
        int number=selectedEpisode==0?plan.episodes[0]:selectedEpisode;
        collecting=true;
        int saved=heightLimit;
        heightLimit=0;
        progress=config["episode_label"]+" "+number;
        provider.Enabled=gridHost.Enabled=checkLevels.Enabled=quality.Enabled=submit.Enabled=dub.Enabled=false;
        scanNote.Text=config["series_progress"];
        try {
            var item=await FindEpisode(plan.kind,number,plan.voice,plan.season,new HashSet<string>(),true);
            if(item!=null)available=item.heights.Where(n=>n>0&&n<=32768).Distinct().OrderByDescending(n=>n).ToArray();
        } catch(Exception){available=new int[0];}
        finally {
            collecting=false;
            heightLimit=saved;
            if(!closed&&scan!=null){
                provider.Enabled=gridHost.Enabled=checkLevels.Enabled=quality.Enabled=submit.Enabled=dub.Enabled=true;
                scanStatus.Text=config["dub_group"]+"  ·  "+plan.voices.Distinct().Count(v=>!IsSubtitle(v));
                int subs=plan.voices.Distinct().Count(IsSubtitle);
                if(subs>0)scanStatus.Text+="      "+config["subtitles_short"]+"  ·  "+subs;
                UpdateQuality();
                if(available.Length>0)QualityMenu();
            }
        }
    }

    static string EpisodeCount(string[] labels,int index){
        if(labels==null || index<0 || index>=labels.Length)return "";
        var match=System.Text.RegularExpressions.Regex.Match(labels[index],@"\((\d+)\s+[^)]*\)$");
        return match.Success?match.Groups[1].Value:"";
    }

    static bool IsSubtitle(string name){
        return name.StartsWith("Субтит",StringComparison.OrdinalIgnoreCase)||
            name.StartsWith("Subtitle",StringComparison.OrdinalIgnoreCase);
    }

    void DubMenu(object sender,EventArgs args){
        if(selectingVoice||collecting||catalogue==null)return;
        if(!dub.IsList){ChooseSeries(sender,args);return;}
        var menu=OptionsMenu(dub.Width);
        var plan=catalogue;
        foreach(bool subs in new[]{false,true}){
            int count=plan.voices.Count(v=>IsSubtitle(v)==subs);
            if(count==0)continue;
            menu.Items.Add(new TrackRow{Heading=true,Enabled=false,
                Text=(subs?config["subtitles_short"]:config["dub_group"])+"   "+count,
                CountLabel=plan.kind=="catalog"?config["episode_count_label"]:""});
            for(int i=0;i<plan.voices.Length;i++){
                string voice=plan.voices[i];
                if(String.IsNullOrWhiteSpace(voice)||IsSubtitle(voice)!=subs)continue;
                string amount=EpisodeCount(plan.labels,i);
                string name=voice;
                if(subs){
                    int split=voice.IndexOf(' ');
                    name=split<0?config["subtitles_short"]:voice.Substring(split+1);
                }
                var entry=new TrackRow{Text=name,CountLabel=amount,Checked=Same(voice,plan.voice),
                    AccessibleName=voice+" "+amount};
                entry.Click+=delegate {if(!Same(voice,plan.voice))UpdateVoice(plan,voice);};
                menu.Items.Add(entry);
            }
        }
        menu.Show(dub,new Point(0,dub.Height+4));
    }

    async void UpdateVoice(Series plan,string voice,int season=0){
        selectingVoice=true;
        provider.Enabled=quality.Enabled=checkLevels.Enabled=manual.Enabled=submit.Enabled=dub.Enabled=gridHost.Enabled=false;
        scanNote.Text=config["scan_dubs"];
        try {
            ResetStreams();
            if(season!=0)await ReadSeries(plan.frame,new {season=season});
            else if(plan.kind=="catalog")await CatalogMenu(0,voice);
            else await ReadSeries(plan.frame,new {voice=voice});
            for(int i=0;i<30 && scan!=null && !closed;i++){
                await Task.Delay(320);
                var next=await FindSeries(plan.kind);
                if(next==null)continue;
                if(season!=0){
                    if(next.season!=season)continue;
                }else if(!Same(next.voice,voice)||next.season!=plan.season)continue;
                if(scan==null||closed)return;
                if(plan.kind=="catalog"){next.labels=plan.labels;next.voices=plan.voices;}
                await ReadSources(next);
                await ReadTvPlayers(next);
                if(plan.kind=="catalog"&&Providers(next).Contains(plan.source))next.source=plan.source;
                if(scan==null||closed)return;
                if(next.episodes.Contains(selectedEpisode))next.episode=selectedEpisode;
                ShowChoices(next,selectedEpisode==0);
                return;
            }
            ScanFailed(config["scan_dub_missing"]);
        }catch(Exception){ScanFailed(config["scan_dub_missing"]);}
        finally{
            selectingVoice=false;
            if(scan!=null)provider.Enabled=quality.Enabled=checkLevels.Enabled=manual.Enabled=gridHost.Enabled=true;
        }
    }

    async void DownloadChosen(object sender,EventArgs args) {
        if(collecting||selectingVoice||catalogue==null||closed)return;
        var plan=catalogue;
        collecting=true;
        seriesButton.Enabled=download.Enabled=choose.Enabled=maximum.Enabled=false;
        int[] numbers=selectedEpisode==0?plan.episodes:new[]{selectedEpisode};
        try{
            Waiting(config["series_progress"]);
            await Collect(plan,numbers,plan.voice,selectedEpisode==0);
        }catch(Exception){if(!closed)ScanFailed(config["player_error"]);}
        finally{
            collecting=false;
            if(!closed){
                maximum.Enabled=seriesButton.Enabled=true;
                choose.Enabled=download.Enabled=Selected!=null;
                sourceButton.Invalidate();
            }
        }
    }
}
