using System;
using System.Drawing;
using System.Linq;
using System.Collections.Generic;
using System.Windows.Forms;
using System.Threading.Tasks;
using Microsoft.Web.WebView2.Core;

internal sealed partial class Player
{
    sealed class Series {
        public string kind {get;set;}
        public string host {get;set;}
        public int season {get;set;}
        public int[] seasons {get;set;}
        public int episode {get;set;}
        public int[] episodes {get;set;}
        public string voice {get;set;}
        public string[] voices {get;set;}
        public string player {get;set;}
        public string title {get;set;}
        public string[] labels {get;set;}
        public bool fixedPlayer {get;set;}
        public string[] sources, sourceLabels;
        public string source;
        public CoreWebView2Frame frame;
    }

    readonly Timer seriesTimer=new Timer {Interval=1450};
    Series catalogue;
    bool discovering,collecting,requestSeries;
    string progress="",deniedCode="";
    int heightLimit;
    readonly Dictionary<string,int[]> playerHeights=new Dictionary<string,int[]>();
    // Read only the visible catalogue controls. Never infer a URL or episode from a CDN path.
    const string CatalogueJs=@"(cmd=>{
      const one=(s,n=document)=>n.querySelector(s), all=(s,n=document)=>Array.from(n.querySelectorAll(s));
      const txt=n=>(n?.textContent||'').trim(), num=n=>parseInt(txt(n))||0;
      const eq=(a,b)=>a.toLowerCase().replace(/\s/g,'')===b.toLowerCase().replace(/\s/g,'');
      const host=location.hostname, film=__FILM__;
      if(innerWidth<380)return null;
      if(one('.pjsplplayerscroll') && /(^|\.)obrut\.show$/i.test(host)){
        const active=all('.pjsplplayerscroll > .pjs-player-active-pl');
        const episodes=active.find(n=>/^(Episode|Серия)\s+\d+/i.test(txt(n)));
        const seasons=active.find(n=>/^(Season|Сезон)\s+\d+/i.test(txt(n)));
        const voice=active.find(n=>n!==episodes&&n!==seasons);
        if(!voice||(!film&&(!episodes||!seasons))||(film&&(episodes||seasons)))return null;
        const options=n=>Array.from(n.parentElement.children).filter(n=>txt(n).length);
        const number=n=>Number(txt(n).match(/\d+$/)?.[0]||0);
        const press=target=>{
            for(const type of ['pointerdown','mousedown','pointerup','mouseup','click'])
                target.dispatchEvent(new MouseEvent(type,{bubbles:true,button:0,buttons:1,view:window}));
        };
        const choose=(current,match)=>{
            const target=options(current).find(match);
            if(target&&target!==current)press(target);
        };
        if(!film&&cmd.season){
            choose(seasons,n=>number(n)===cmd.season);
            // PlayerJS opens a branch. It applies the new season only after
            // the user picks an episode from that branch.
            setTimeout(()=>{
                const first=all('.pjsplplayerscroll > *').find(n=>/^(Episode|Серия)\s+\d+/i.test(txt(n)));
                if(first)press(first);
            },250);
        }
        if(!film&&cmd.episode)choose(episodes,n=>number(n)===cmd.episode);
        if(cmd.voice)choose(voice,n=>eq(txt(n),cmd.voice));
        if(cmd.play){
            const v=one('video');
            if(v?.paused)document.elementFromPoint(innerWidth/2,innerHeight/2)?.click();
        }
        return {kind:'turbo',host,player:'Turbo',title:document.title,
            season:film?0:number(seasons),seasons:film?[]:options(seasons).map(number),episode:film?1:number(episodes),
            episodes:film?[1]:options(episodes).map(number),voice:txt(voice),voices:options(voice).map(txt)};
      }
      if(one('.allplay__control') && (film||one('[data-select=episodeType1]')&&one('[data-select=translationType1]'))){
        const panel=k=>one('[data-select='+k+'Type1]');
        const current=k=>txt(panel(k)?.querySelector('.select__item-text'));
        const options=k=>Array.from(panel(k)?.querySelectorAll('button.select__drop-item:not([disabled])')||[]);
        const number=s=>Number(s.match(/\d+$/)?.[0]||0);
        const choose=(k,match)=>options(k).find(n=>match(txt(n)))?.click();
        if(cmd.season)choose('season',s=>number(s)===cmd.season);
        if(cmd.voice)choose('translation',s=>eq(s,cmd.voice));
        if(cmd.episode)choose('episode',s=>number(s)===cmd.episode);
        const label=all('button').map(txt).find(s=>/^(Озвучка|Audio track|Audio)\s*\(/i.test(s));
        const track=current('translation')||label?.replace(/^(Озвучка|Audio track|Audio)\s*/i,'');
        if(!track||film&&panel('episode'))return null;
        const names=options('translation').map(txt);
        return {kind:'alloha',host,player:'Alloha',season:film?0:number(current('season')),
            seasons:film?[]:options('season').map(n=>number(txt(n))),episode:film?1:number(current('episode')),
            episodes:film?[1]:options('episode').map(n=>number(txt(n))),voice:track,voices:names.length?names:[track]};
      }
      if(one('.episodeSelect .ultimateSelect_option')){
        const opts=k=>all('.'+k+'Select .ultimateSelect_option');
        const picked=k=>one('.'+k+'Select .ultimateSelect_valueTrigger-label');
        if(cmd.season) opts('season').find(n=>num(n)===cmd.season)?.click();
        if(cmd.voice) opts('voice').find(n=>eq(txt(n),cmd.voice))?.click();
        if(cmd.episode) opts('episode').find(n=>num(n)===cmd.episode)?.click();
        return {kind:'main',host,player:host,season:num(picked('season')),seasons:opts('season').map(num),episode:num(picked('episode')),
          episodes:opts('episode').map(num),voice:txt(picked('voice')),voices:opts('voice').map(txt)};
      }
      if(one('.selectors') && /(^|\.)yummyani\.me$/.test(host)) {
        const controls=all('.selectors [class$=control]');
        const values=all('.selectors [class$=singleValue]').map(txt);
        const panel=one('#video')||document;
        const active=one('.Y56k.pQCG',panel);
        const group=active?.parentElement||all('div',panel).find(n=>n.childElementCount>=2&&n.firstElementChild?.innerText==='1'&&n.children[1]?.innerText==='2'&&n.offsetWidth>0);
        if(!group||values.length<2)return null;
        const items=Array.from(group.children).filter(n=>/^\d+$/.test(txt(n)));
        const bg=n=>getComputedStyle(n).backgroundColor;
        const selected=active||items.find(n=>items.filter(a=>bg(a)===bg(n)).length===1 && !n.matches(':hover'));
        const clean=s=>s.replace(/^(Озвучка|Озвучення|Dub|Voiceover|Плеер|Player)\s+/i,'').replace(/\s*\(\d+[^)]*\)$/,'').trim();
        const field=controls[cmd.menu??cmd.index??0]?.querySelector('input');
        const root=document.getElementById(field?.getAttribute('aria-controls'))||one('.selectors');
        const options=all('[role=option],[class$=option]',root).filter(n=>n.offsetWidth);
        if(cmd.menu!==undefined && field?.getAttribute('aria-expanded')!=='true'){
            controls[cmd.menu]?.scrollIntoView({block:'center'});
            if(field){
                field.focus();
                field.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',keyCode:40,bubbles:true}));
            }else controls[cmd.menu]?.dispatchEvent(new MouseEvent('mousedown',{bubbles:true,button:0}));
        }
        if(cmd.dismiss && field){
            field.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',keyCode:27,bubbles:true}));
            field.blur();
        }
        if(cmd.pick)options.find(n=>eq(clean(n.innerText),cmd.pick))?.click();
        if(cmd.episode)items.find(n=>num(n)===cmd.episode)?.click();
        if(cmd.reveal) (one('iframe',panel)||group).scrollIntoView({block:'center'});
        return {kind:'catalog',host,title:txt(one('.titles h1'))||document.title,
            labels:cmd.list?options.map(n=>n.innerText.replace(/^(Озвучка|Озвучення|Dub|Voiceover|Плеер|Player)\s+/i,'').trim()):[],
            fixedPlayer:controls[1]?.getAttribute('aria-disabled')==='true'||!!controls[1]?.querySelector('input:disabled'),
            player:clean(values[1]),season:0,episode:num(selected),
            episodes:items.map(num),voice:clean(values[0]),voices:cmd.list?options.map(n=>clean(n.innerText)):[clean(values[0])]};
      }
      if(one('.player_box') || /kodik/i.test(host)){
        const selects=all('select');
        const ep=selects.find(s=>Array.from(s.options).some(n=>/^\d+\s+(серия|episode|серія)/i.test(txt(n))));
        const sn=selects.find(s=>/^\d+\s+(сезон|season)/i.test(txt(s.selectedOptions[0])));
        const dub=selects.find(s=>s!==sn&&s!==ep&&s.offsetWidth>0);
        if(!ep||!dub)return null;
        const clean=n=>txt(n).replace(/\s*\(\d+[^)]*\)$/,'').trim();
        const pick=(s,fn)=>{let o=Array.from(s.options).find(fn);if(o&&!o.selected){s.selectedIndex=o.index;s.dispatchEvent(new Event('change',{bubbles:true}))}};
        if(cmd.season&&sn)pick(sn,n=>num(n)===cmd.season);
        if(cmd.voice)pick(dub,n=>eq(clean(n),cmd.voice));
        if(cmd.episode)pick(ep,n=>num(n)===cmd.episode);
        return {kind:'kodik',host,player:'Kodik',season:num(sn?.selectedOptions[0]),seasons:Array.from(sn?.options||[]).map(num),episode:num(ep.selectedOptions[0]),
           episodes:Array.from(ep.options).map(num),voice:clean(dub.selectedOptions[0]),voices:Array.from(dub.options).map(clean)};
      }
      return null;
    })";

    async Task<Series> ReadSeries(CoreWebView2Frame frame,object command) {
        try {
            if(closed || (frame!=null && frame.IsDestroyed()!=0))return null;
            string js=CatalogueJs.Replace("__FILM__",MoviePage?"true":"false")+"("+json.Serialize(command)+")";
            string raw=frame==null ? await web.CoreWebView2.ExecuteScriptAsync(js) : await frame.ExecuteScriptAsync(js);
            if(raw=="null"||closed)return null;
            var data=json.Deserialize<Series>(raw);
            if(data==null || data.episodes==null || data.voices==null || String.IsNullOrWhiteSpace(data.voice))return null;
            data.episodes=data.episodes.Where(i=>i>0 && i<10000).Distinct().OrderBy(i=>i).ToArray();
            if(data.episodes.Length<1 || data.episodes.Length>500)return null;
            if(data.kind=="turbo"||data.kind=="alloha"){
                data.sources=new[]{data.player};
                var link=new Uri(config["url"]);
                data.title=web.CoreWebView2.DocumentTitle;
                if(String.IsNullOrEmpty(data.title)||data.title.StartsWith("KinoSave"))
                    data.title="KinoSave · "+link.AbsolutePath.Trim('/').Split('/').Last();
            }
            data.frame=frame;
            return data;
        } catch(Exception){return null;}
    }

    async Task<Series> FindSeries(string kind=null) {
        if(closed || web.CoreWebView2==null)return null;
        var top=await ReadSeries(null,new {});
        if(top!=null && (kind==null||kind==top.kind))return top;
        foreach(var f in frames.ToArray()){
            var entry=await ReadSeries(f,new {});
            if(entry!=null && (kind==null||entry.kind==kind))return entry;
        }
        return null;
    }

    bool checkedTurbo;
    string[] pagePlayers=new string[0];
    bool PagePlayer(Series plan){
        return (plan.kind=="turbo"||plan.kind=="alloha")&&pagePlayers.Contains(plan.player);
    }

    async Task<bool> SelectPagePlayer(string name){
        string raw=await web.CoreWebView2.ExecuteScriptAsync(@"(choice=>{
            const items=Array.from(document.querySelectorAll('.player-select-menu .player-select-item'));
            const label=n=>n.textContent.trim().replace(/^\d+\s*/,'').toLowerCase();
            const names=['Turbo','Alloha'].filter(p=>items.some(n=>label(n)===p.toLowerCase()));
            const selected=items.find(n=>label(n)===choice.toLowerCase());
            if(choice&&selected&&!selected.classList.contains('active'))selected.click();
            return names;
        })("+json.Serialize(name)+")");
        if(closed||scan==null||raw=="null")return false;
        pagePlayers=json.Deserialize<string[]>(raw)??new string[0];
        return pagePlayers.Contains(name);
    }

    async void SwitchProvider(string name){
        if(closed||scan==null||selectingVoice||collecting)return;
        selectingVoice=true;
        try {
            Waiting(config["scan_players"]);
            manual.Visible=false;
            ResetStreams();
            detectedPlayer=name;
            bool tv=HostMatches(pageHost,"yummyanime.tv");
            if(tv?await OpenTvTab(name):await SelectPagePlayer(name)){
                for(int i=0;i<60&&!closed&&scan!=null;i++){
                    await Task.Delay(400);
                    var plan=await FindSeries(name.ToLowerInvariant());
                    if(plan==null||closed||scan==null)continue;
                    if(tv)await ReadTvPlayers(plan);
                    if(!closed&&scan!=null)ShowChoices(plan);
                    return;
                }
            }
            ScanFailed(config["scan_empty"]);
        } catch(Exception){if(!closed)ScanFailed(config["player_error"]);}
        finally{selectingVoice=false;}
    }

    DateTime preferredSince;
    async Task PreferPagePlayer(){
        if(!requestSeries||!(MoviePage||SeriesPage)||closed)return;
        if(!checkedTurbo){
            await SelectPagePlayer("");
            if(pagePlayers.Length==0||closed||scan==null||!requestSeries)return;
            var target=Ordered(pagePlayers).FirstOrDefault();
            if(resume!=null)target=resume.players.FirstOrDefault(p=>pagePlayers.Contains(p))??target;
            checkedTurbo=true;
            preferredSince=DateTime.UtcNow;
            await OpenCandidate(target);
        }else if(detectedPlayer!=""&&(DateTime.UtcNow-preferredSince).TotalSeconds>15){
            var other=pagePlayers.FirstOrDefault(p=>p!=detectedPlayer);
            if(other!=null&&resume==null&&autoFallback){
                Report(detectedPlayer,"playback");
                await OpenCandidate(other);
            }
            preferredSince=DateTime.MaxValue;
        }
    }

    async Task OpenCandidate(string name) {
        ResetStreams();
        if(!await SelectPagePlayer(name)||closed||scan==null)return;
        detectedPlayer=name;
        scanTitle.Text=name;
        scanStatus.Text=config["scan_players"];
    }

    async void DetectSeries(object sender,EventArgs e) {
        if(closed||discovering||collecting||selectingVoice||probing||(scan!=null&&!requestSeries)||web.CoreWebView2==null)return;
        discovering=true;
        try{
            await PreferPagePlayer();
            await DetectMoviePlayer();
            var current=await FindSeries();
            if(closed||collecting||probing||selectingVoice||(scan!=null&&!requestSeries))return;
            if(requestSeries&&current!=null&&HostMatches(pageHost,"yummyanime.tv")&&!tvChecked&&resume==null){
                current=await PreferredTvPlayer(current);
                if(closed||!requestSeries||scan==null)return;
            }
            if(requestSeries && checkedTurbo && current!=null && !Same(current.player,detectedPlayer))return;
            if(requestSeries && current!=null && (SeriesPage||MoviePage) && !checkedTurbo && pagePlayers.Length==0
                && (DateTime.UtcNow-scanBegan).TotalSeconds<8)return;
            bool first=catalogue==null;
            catalogue=current;
            seriesButton.Visible=current!=null;
            if(first!=(current==null)&&!rejected)hint.Text=DefaultHint;
            if(current!=null && requestSeries && !manualSelection) {
                requestSeries=false;
                if(resume==null)ChooseSeries(seriesButton,EventArgs.Empty);
                else await ResumeDownload(current);
            }
        } catch(Exception){ /* Navigation may replace the page while menus load. */ }
        finally { discovering=false; }
    }

    static bool Same(string a,string b) {
        return !String.IsNullOrEmpty(a) && String.Equals(a.Replace(" ",""),(b??"").Replace(" ",""),StringComparison.OrdinalIgnoreCase);
    }

    async Task<Series> CatalogMenu(int index,string pick) {
        Series choices=null;
        for(int i=0;i<2&&!closed;i++){
            await ReadSeries(null,new {menu=index});
            for(int j=0;j<8&&!closed;j++){
                await Task.Delay(160);
                choices=await ReadSeries(null,new {list=true,index=index});
                if(choices!=null && choices.voices.Length>0)break;
            }
            if(choices!=null && choices.voices.Length>0)break;
            await ReadSeries(null,new {dismiss=true,index=index});
        }
        if(closed||choices==null)return null;
        if(pick!=null && choices.voices.Any(n=>Same(n,pick))){
            await ReadSeries(null,new {pick=pick,index=index});
            await Task.Delay(900);
        } else await ReadSeries(null,new {dismiss=true,index=index});
        return choices;
    }

    async Task ReadSources(Series plan) {
        if(plan.kind!="catalog")return;
        // React Select disables its second control if this dub has just one player.
        if(plan.fixedPlayer)plan.sources=new[]{plan.player};
        else {
            var list=await CatalogMenu(1,null);
            if(list!=null && Same(list.voice,plan.voice) && list.voices.Any(v=>Same(v,plan.player))){
                plan.sources=list.voices;
                plan.sourceLabels=list.labels;
            }
        }
    }

    BarButton Choice(string name,string text,int x,int y,int width) {
        var button=new BarButton {AccessibleName=name,Text=text,UseMnemonic=false,FlatStyle=FlatStyle.Flat,
            BackColor=surface,ForeColor=ForeColor,Border=edge,Location=new Point(x,y),
            Size=new Size(width,40),Cursor=Cursors.Hand};
        button.FlatAppearance.BorderSize=0;
        return button;
    }

    // Zero denotes a deliberate selection of the whole season.
    void EpisodeGrid(Panel dialog,Series plan,int rows,bool wholeSeason,System.Action<int> changed) {
        string caption=plan.season>0?config["season_label"]+" "+plan.season:config["episode_label"];
        string all=config["full_season"]+"  ("+plan.episodes.Length+")";
        int width=Math.Min(267,TextRenderer.MeasureText(all,Font).Width+36);
        if(plan.seasons!=null && plan.seasons.Length>1){
            var selectSeason=Choice(config["season_label"],caption,24,20,Math.Min(216,440-width));
            selectSeason.IsList=true;
            selectSeason.Click+=delegate {
                var menu=OptionsMenu(selectSeason.Width);
                foreach(int n in plan.seasons.Where(n=>n>0).Distinct().OrderBy(n=>n)){
                    var entry=Option(config["season_label"]+" "+n,n==plan.season);
                    entry.Click+=delegate {if(n!=plan.season)UpdateVoice(plan,plan.voice,n);};
                    menu.Items.Add(entry);
                }
                menu.Show(selectSeason,new Point(0,selectSeason.Height+4));
            };
            dialog.Controls.Add(selectSeason);
        } else dialog.Controls.Add(new Label{Text=caption,Font=new Font("Segoe UI Semibold",12),AutoEllipsis=true,
            Size=new Size(444-width,34),Location=new Point(21,28)});
        var buttons=new Dictionary<int,BarButton>();
        buttons[0]=Choice(all,all,480-width,20,width);
        dialog.Controls.Add(buttons[0]);
        var grid=new Panel{Location=new Point(24,80),Size=new Size(478,rows*48-8),AutoScroll=true};
        dialog.Controls.Add(grid);
        for(int i=0;i<plan.episodes.Length;i++){
            int n=plan.episodes[i];
            var button=Choice(config["episode_label"]+" "+n,n.ToString(),i%8*58,i/8*48,50);
            button.Compact=true;
            grid.Controls.Add(button);
            buttons[n]=button;
        }
        System.Action<int> select=number=>{
            changed(number);
            foreach(var pair in buttons){
                var button=pair.Value;
                bool active=pair.Key==number;
                button.BackColor=active?Color.FromArgb(10,117,105):surface;
                button.Border=active?Color.FromArgb(10,117,105):edge;
                button.ForeColor=active?Color.White:ForeColor;
                button.Invalidate();
            }
        };
        foreach(var pair in buttons){
            int number=pair.Key;
            pair.Value.Click+=delegate {select(number);};
        }
        int current=plan.episode>0 && buttons.ContainsKey(plan.episode)?plan.episode:plan.episodes[0];
        select(wholeSeason?0:current);
        grid.ScrollControlIntoView(buttons[current]);
    }

    static bool Belongs(Media m,string host) {
        string source;
        Uri referer;
        return m.headers.TryGetValue("Referer",out source) && Uri.TryCreate(source,UriKind.Absolute,out referer)
            && referer.Host==host;
    }

    async Task<Series> SelectEpisode(string kind,int episode,string voice,int season) {
        var current=await FindSeries(kind);
        if(current==null)return null;
        if(!Same(current.voice,voice)){
            ResetStreams();
            if(kind=="catalog")await CatalogMenu(0,voice);
            else if(current.voices.Any(v=>Same(v,voice)))await ReadSeries(current.frame,new {voice=voice});
            else return null;
            await Task.Delay(2000);
            current=await FindSeries(kind);
        }
        if(current==null || !Same(current.voice,voice) || !current.episodes.Contains(episode))return null;
        if(kind=="catalog"&&!Same(current.player,catalogue.source)){
            ResetStreams();
            await CatalogMenu(1,catalogue.source);
            current=await FindSeries(kind);
            if(current==null||!Same(current.player,catalogue.source)||!Same(current.voice,voice))return null;
            await Task.Delay(1800);
        }
        if(season!=current.season)return null;
        if(kind=="catalog")await ReadSeries(null,new {reveal=true});
        if(current.episode!=episode) {
            ResetStreams();
            await ReadSeries(current.frame,new {episode=episode});
            await Task.Delay(kind=="main"?750:1900);
        }
        for(int i=0;i<10&&!closed;i++){
            current=await FindSeries(kind);
            if(current!=null && current.episode==episode && Same(current.voice,voice)
                && (kind!="catalog"||Same(current.player,catalogue.source))
                && season==current.season)return current;
            await Task.Delay(450);
        }
        return null;
    }

    // The series page can replace the initial iframe after showing its controls.
    // Wait for the active player and only press play while it is still idle.
    bool playbackError;
    async Task<string> StartAlloha(){
        const string play=@"(()=>{
            if(innerWidth<380||innerHeight<180||!document.querySelector('.allplay__control'))return null;
            const videos=Array.from(document.querySelectorAll('video'));
            if(videos.some(v=>!v.paused&&v.readyState>=1))return location.hostname;
            if(videos.some(v=>v.error)||/Ошибка воспроизведения|Playback error|Помилка відтворення/i.test(document.body.innerText))return false;
            if(videos.some(v=>!v.paused))return null;
            const button=Array.from(document.querySelectorAll('button.allplay__control'))
                .find(n=>!n.disabled&&n.offsetWidth&&n.offsetHeight&&/^(Воспроизвести|Play|Відтворити)/i.test(n.textContent.trim()));
            if(button){
                if(!button.dataset.umdPlay){
                    button.dataset.umdPlay=String(Date.now());
                    button.click();
                }else if(Date.now()-Number(button.dataset.umdPlay)>4500&&videos.every(v=>v.readyState===0)){
                    button.dataset.umdPlay='done';
                    button.click();
                }
            }
            return null;
        })()";
        for(int i=0;i<38&&!closed;i++){
            foreach(var frame in frames.ToArray()){
                try {
                    if(frame.IsDestroyed()!=0)continue;
                    string result=await frame.ExecuteScriptAsync(play);
                    if(result=="false"){playbackError=true;return null;}
                    if(result!="null"&&!String.IsNullOrEmpty(result))return json.Deserialize<string>(result);
                } catch(Exception){ /* The page can replace this frame. */ }
            }
            await Task.Delay(500);
        }
        return null;
    }

    bool limitMiss;
    async Task<Media> FindEpisode(string kind,int number,string voice,int season,HashSet<string> used,bool preview=false) {
        var state=await SelectEpisode(kind,number,voice,season);
        if(state==null||closed)return null;
        string host=state.host;
        bool embeddedAlloha=kind=="catalog" && Same(state.player,"Alloha");
        if(kind=="alloha"||embeddedAlloha){
            ShowProgress("Alloha   ·   "+voice+"   ·   "+progress);
            host=await StartAlloha();
            if(String.IsNullOrEmpty(host)||closed)return null;
        } else if(kind=="turbo"){
            ShowProgress(state.player+"   ·   "+voice+"   ·   "+progress);
            await ReadSeries(state.frame,new {play=true});
        } else if(kind=="catalog"&&!Same(state.player,"Kodik")){
            host=await StartCatalogueVideo();
            if(String.IsNullOrEmpty(host)||closed)return null;
        } else if(kind!="main") {
            string provider="Kodik";
            ShowProgress(provider+"   ·   "+voice+"   ·   "+progress);
            // A cross-origin frame can exist several seconds before its document is ready.
            const int attempts=40;
            for(int i=0;i<attempts&&!closed;i++){
                if(kind=="catalog"&&i%5==0)await ReadSeries(null,new {reveal=true});
                bool found=false;
                foreach(var frame in frames.ToArray()) {
                    if(frame.IsDestroyed()!=0)continue;
                    try{
                        var raw=await frame.ExecuteScriptAsync(@"(()=>{
                           if(!/kodik/i.test(location.hostname)||innerWidth<380)return null;
                           const play=document.querySelector('.play_button');
                           if(play && play.offsetWidth && play.offsetHeight){
                               play.click();
                               return location.hostname;
                           }
                           const video=document.querySelector('video');
                           return video && !video.paused ? location.hostname : null;
                        })()");
                        if(raw!="null"){host=json.Deserialize<string>(raw);found=true;break;}
                    }catch(Exception){}
                }
                if(found)break;
                if(i==18)ShowProgress(provider+"   ·   "+config["scan_timeout"]);
                if(i==attempts-1)return null;
                await Task.Delay(500);
            }
        }
        for(int i=0;i<(kind=="alloha"||embeddedAlloha?125:55)&&!closed;i++){
            await Task.Delay(450);
            if(closed)return null;
            var media=streams.Where(m=>Belongs(m,host)&&!used.Contains(m.url)).ToArray();
            bool master=kind=="main"||kind=="turbo"||kind=="catalog"&&!embeddedAlloha&&!Same(state.player,"Kodik");
            int[] levels;
            if(!playerHeights.TryGetValue(host,out levels))levels=new int[0];
            if(!master&&heightLimit>0&&levels.Length>0&&levels.All(h=>h>heightLimit)){
                limitMiss=true;return null;
            }
            // Alloha initially plays a 480p master even when the visible menu
            // offers higher levels. Wait for the selected level, not the first URL.
            int target=levels.Where(h=>heightLimit==0||h<=heightLimit).DefaultIfEmpty().Max();
            bool alloha=kind=="alloha"||embeddedAlloha;
            if(alloha&&target>0&&media.Any(m=>m.priority==2&&!m.hasAudioMenu&&m.heights.Contains(target)))master=true;
            var best=master ? media.Where(m=>m.priority==2 && m.bestHeight>0 && !m.hasAudioMenu)
                    .OrderByDescending(m=>m.heights.Where(h=>heightLimit==0||h<=heightLimit).DefaultIfEmpty().Max()).FirstOrDefault()
                  : media.FirstOrDefault(m=>m.seconds>120 && m.playbackHeight>0 &&
                      (heightLimit==0||m.playbackHeight<=heightLimit)&&(target==0||m.selectedLevel==target));
            if(best==null||alloha&&master&&!best.heights.Contains(target))continue;
            // A redirected variant can use a different CDN. Require a single master in
            // this generation and the same frame and a long on-demand playlist.
            var longVariant=media.FirstOrDefault(m=>m.priority==1&&m.seconds>120 &&
                (LinkedTo(m,best)||(media.Count(x=>x.priority==2)==1||alloha&&m.selectedLevel==target)&&
                m.headers["Referer"]==best.headers["Referer"]));
            if(master&&kind!="main"&&longVariant==null)continue;
            if(master&&longVariant!=null)best.seconds=longVariant.seconds;
            var verified=await FindSeries(kind);
            if(verified==null||verified.episode!=number||!Same(verified.voice,voice)||
                verified.season!=state.season||!Same(verified.player,state.player))return null;
            if(!master)best.heights=levels.Length>0?levels:new[]{best.playbackHeight};
            if(preview)return alloha&&levels.Length>0?new Media{heights=levels}:best;
            if(heightLimit>0 && !best.heights.Any(h=>h<=heightLimit)){
                limitMiss=true;return null;
            }
            best.heightLimit=heightLimit;
            if(!String.IsNullOrWhiteSpace(verified.title))best.title=verified.title;
            best.episode=number;
            best.voice=voice;
            best.season=state.season;
            best.quickDownload=true;
            ShowProgress(config["player_testing"]+"   "+progress);
            string access=await Probe(json.Serialize(best),generation);
            if(IsDenied(access))deniedCode=access;
            if(access=="404"||access=="410")probeFailure="missing";
            if(access=="TLS")probeFailure="tls";
            if(closed||access!="OK")return null;
            return best;
        }
        return null;
    }

    async Task Collect(Series plan,int[] episodes,string voice,bool wholeSeason) {
        var ready=await CollectRoutes(plan,episodes,voice);
        if(closed)return;
        var missing=episodes.Except(ready.Select(m=>m.episode)).ToArray();
        if(ready.Count==0){
            ScanFailed(routeFailure);
            return;
        }
        if(missing.Length>0 && resume==null){
            string summary=config["series_added"]+"  "+ready.Count+" / "+episodes.Length+
                "\n\n"+config["series_missing"]+"  "+String.Join(", ",missing)+"\n"+routeFailure;
            MessageBox.Show(scan,summary,config["series_button"],MessageBoxButtons.OK,MessageBoxIcon.Information);
        }
        foreach(var media in ready.OrderBy(m=>m.episode)){
            media.wholeSeason=wholeSeason;
            Console.WriteLine("EPISODE "+json.Serialize(media));
        }
        if(ready.Count==1 && episodes.Length==1 && !wholeSeason && ready[0].provider=="Alloha"
            && KeepPlaying())return;
        if(ready.Count>0)Close();
        else hint.Text=config["player_no_stream"];
    }

    bool KeepPlaying(){
        string pid;
        int id;
        if(!config.TryGetValue("ownerPid",out pid)||!Int32.TryParse(pid,out id))return false;
        // The parent closes this window when the task ends. Also exit on parent failure.
        try {
            var owner=System.Diagnostics.Process.GetProcessById(id);
            owner.EnableRaisingEvents=true;
            owner.Exited+=delegate {if(!closed && IsHandleCreated)BeginInvoke(new System.Action(Close));};
            FormClosed+=delegate {owner.Dispose();};
            if(owner.HasExited)return false;
            seriesTimer.Stop();
            qualityTimer.Stop();
            if(pulse!=null)pulse.Stop();
            if(scan!=null)scan.Hide();
            web.CoreWebView2.IsMuted=true;
            web.CoreWebView2.Settings.AreDefaultScriptDialogsEnabled=false;
            web.CoreWebView2.WebResourceResponseReceived-=OnResponse;
            ShowInTaskbar=false;
            Opacity=0;
            Console.WriteLine("BACKGROUND");
            return true;
        } catch(Exception){return false;}
    }
}
