using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;

// A route is another player offered on the same page. Its public controls must
// confirm the exact selection before a stream is accepted.
internal sealed partial class Player {
    sealed class Recipe {
        public string site {get;set;}
        public bool movie {get;set;}
        public int season {get;set;}
        public int episode {get;set;}
        public string voice {get;set;}
        public string[] players {get;set;}
    }

    Recipe resume;
    bool autoFallback;
    string[] order;
    Dictionary<string,string> notes;
    string routeFailure,probeFailure;

    void LoadRoutes(){
        string value;
        autoFallback=!config.TryGetValue("autoFallback",out value)||value=="1";
        order=config.TryGetValue("playerOrder",out value)?value.Split(','):new[]{"Turbo","Main","Kodik","Alloha","Yummy","CVH"};
        notes=config.TryGetValue("playerNotes",out value)?json.Deserialize<Dictionary<string,string>>(value):new Dictionary<string,string>();
        if(automatic&&config.TryGetValue("retryPlan",out value))resume=json.Deserialize<Recipe>(value);
    }

    IEnumerable<string> Ordered(IEnumerable<string> names){
        return order.Where(p=>names.Any(n=>Same(n,p))).Distinct();
    }

    string[] Providers(Series plan){
        if(PagePlayer(plan))return Ordered(pagePlayers).ToArray();
        if(plan.kind=="catalog")return Ordered(plan.sources??new[]{plan.player})
            .Where(s=>s=="Kodik"||s=="Alloha"||s=="Yummy"||s=="CVH").ToArray();
        if(RouteSite(plan)=="tv"||plan.kind=="main"||plan.kind=="kodik")return Ordered(plan.sources??new[]{plan.kind=="main"?"Main":"Kodik"}).ToArray();
        return new[]{plan.player};
    }

    string tvPrimary="Main";
    bool tvChecked;
    async Task ReadTvPlayers(Series plan){
        if(!HostMatches(pageHost,"yummyanime.tv"))return;
        if(plan.kind!="main"&&plan.kind!="kodik"&&plan.kind!="alloha")return;
        var hasTab=await web.CoreWebView2.ExecuteScriptAsync(@"Array.from(document.querySelectorAll('span')).some(
            n=>n.offsetWidth&&n.textContent.trim().toLowerCase()==='kodik'&&Array.from(n.parentElement.children)
            .some(s=>s.textContent.trim().toLowerCase()==='смотреть онлайн'))");
        if(plan.kind!="kodik")tvPrimary=plan.kind=="alloha"?"Alloha":"Main";
        plan.source=plan.kind=="kodik"?"Kodik":tvPrimary;
        plan.sources=hasTab=="true"?new[]{tvPrimary,"Kodik"}:new[]{plan.source};
    }

    async Task<Series> PreferredTvPlayer(Series current){
        await ReadTvPlayers(current);
        if(tvChecked||resume!=null||closed||current.sources==null||!autoFallback)return current;
        tvChecked=true;
        var preferred=Providers(current).FirstOrDefault();
        if(preferred==null||preferred==current.source)return current;
        ResetStreams();
        if(!await OpenTvTab(preferred))return current;
        for(int i=0;i<24&&!closed;i++){
            await Task.Delay(350);
            var active=await FindSeries(preferred.ToLowerInvariant());
            if(active!=null)return active;
        }
        Report(preferred,"playback");
        if(!closed)await OpenTvTab(current.source);
        return null;
    }

    string DisplayProvider(string name){
        return name=="Main"?config["main_player"]:name;
    }

    async Task<bool> OpenTvTab(string player){
        string tab=player=="Kodik"?"kodik":"смотреть онлайн";
        var ok=await web.CoreWebView2.ExecuteScriptAsync(@"(label=>{
            const target=Array.from(document.querySelectorAll('span')).find(n=>n.offsetWidth&&
                n.textContent.trim().toLowerCase()===label&&Array.from(n.parentElement.children)
                .some(s=>s.textContent.trim().toLowerCase()==='kodik'));
            if(!target)return false;
            target.click();return true;
        })("+json.Serialize(tab)+")");
        return ok=="true";
    }

    static string TrackKey(string name){
        // Keep language, subtitles, studio variants and ambiguous generic dubs distinct.
        // Turbo decorates Russian studio names with its own audio-type prefix.
        return Regex.Replace(name??"", @"^\(RU\)\s+(?:MVO|DVO|VO|DUB)\s*\|\s*", "", RegexOptions.IgnoreCase).Trim();
    }

    static string MatchTrack(Series plan,string requested){
        if(Same(plan.voice,requested))return plan.voice;
        var exact=plan.voices.FirstOrDefault(v=>Same(v,requested));
        if(exact!=null)return exact;
        var key=TrackKey(requested);
        if(Regex.IsMatch(key, @"^(Official|Original|DUB|MVO|DVO|VO|Лицензия|Дублированный)$", RegexOptions.IgnoreCase))return null;
        var matches=plan.voices.Where(v=>Same(TrackKey(v),key) &&
            (Same(v,TrackKey(v))||Same(requested,key))).Distinct().ToArray();
        return matches.Length==1?matches[0]:null;
    }

    string RouteSite(Series plan){
        return plan.kind=="catalog"?"catalog":HostMatches(pageHost,"yummyanime.tv")?"tv":
            (SeriesPage||MoviePage)?"kino":"";
    }

    async Task<Series> PrepareRoute(Series plan,string target,string voice,int season){
        string kind=plan.kind;
        if(kind=="catalog"){
            if(!Same(plan.voice,voice)){
                ResetStreams();
                await CatalogMenu(0,voice);
            }
            catalogue.source=target;
            var current=await FindSeries(kind);
            if(current==null||!Same(current.voice,voice))return null;
            return current;
        }
        if(RouteSite(plan)=="kino"||RouteSite(plan)=="tv"){
            kind=target.ToLowerInvariant();
            if(await FindSeries(kind)==null){
                ResetStreams();
                if(RouteSite(plan)=="tv"){
                    if(!await OpenTvTab(target))return null;
                }else if(!await SelectPagePlayer(target))return null;
            }
        }
        for(int i=0;i<32&&!closed;i++){
            var entry=await FindSeries(kind);
            if(entry!=null){
                if(entry.season==season)return entry;
                if(entry.seasons==null||!entry.seasons.Contains(season))return null;
                ResetStreams();
                await ReadSeries(entry.frame,new {season=season});
                for(int j=0;j<20&&!closed;j++){
                    await Task.Delay(350);
                    entry=await FindSeries(kind);
                    if(entry!=null&&entry.season==season)return entry;
                }
                return null;
            }
            await Task.Delay(400);
        }
        return null;
    }

    bool LinkedTo(Media variant,Media master){
        Media parent;
        return masters.TryGetValue(variant.url,out parent)&&parent==master;
    }

    async Task<string> StartCatalogueVideo(){
        // Only use the single visible iframe selected by the outer catalogue.
        for(int i=0;i<20&&!closed;i++){
            var active=await web.CoreWebView2.ExecuteScriptAsync(@"(()=>{
                let frames=[...document.querySelectorAll('#video iframe')].filter(f=>f.src&&f.offsetWidth>380&&f.offsetHeight>180);
                return frames.length===1?new URL(frames[0].src,location.href).hostname:null;
            })()");
            if(active!="null")foreach(var frame in frames.ToArray()){
                try{
                    if(frame.IsDestroyed()!=0)continue;
                    var host=await frame.ExecuteScriptAsync(@"(host=>{
                        if(host!==location.hostname||innerWidth<380)return null;
                        const v=[...document.querySelectorAll('video')].filter(e=>e.offsetWidth>360);
                        if(v.length!==1)return null;
                        if(v[0].paused)v[0].play().catch(()=>{});
                        return !v[0].paused&&v[0].readyState>=1?host:null;
                    })("+active+")");
                    if(host!="null")return json.Deserialize<string>(host);
                }catch(Exception){}
            }
            await Task.Delay(450);
        }
        return null;
    }

    void Report(string name,string result){
        if(!closed&&order.Contains(name))Console.WriteLine("RESULT "+name+" "+result);
    }

    async Task ResumeDownload(Series plan){
        collecting=true;
        try{
            if(resume.site!=RouteSite(plan)||MoviePage!=resume.movie||resume.players==null||resume.episode<1){Close();return;}
            await Collect(plan,new[]{resume.episode},resume.voice,false);
        }catch(Exception){if(!closed)Close();}
        finally{collecting=false;}
    }

    async Task<List<Media>> CollectRoutes(Series plan,int[] episodes,string voice){
        var ready=new List<Media>();
        var used=new HashSet<string>();
        string site=RouteSite(plan);
        int season=resume==null?plan.season:resume.season;
        var names=Providers(plan);
        string first=plan.source??names.FirstOrDefault();
        var routes=resume!=null?resume.players.Where(order.Contains).Distinct().ToArray():
            new[]{first}.Concat(autoFallback?names:new string[0]).Where(n=>!String.IsNullOrEmpty(n)).Distinct().ToArray();
        var core=web.CoreWebView2;
        bool wasMuted=core.IsMuted;
        core.IsMuted=true;
        web.Enabled=false;
        var failures=new List<string>();
        routeFailure=config["route_exhausted"];
        try{
            for(int pass=0;pass<routes.Length&&!closed;pass++){
                var pending=episodes.Where(n=>!ready.Any(item=>item.episode==n)).ToArray();
                if(pending.Length==0)break;
                string name=routes[pass];
                ShowProgress(DisplayProvider(name)+"   ·   "+(pass==0?config["scan_players"]:config["route_switching"]));
                Series state=null;
                try{state=await PrepareRoute(plan,name,voice,season);}catch(Exception){}
                string track=state==null?null:MatchTrack(state,voice);
                if(track==null){
                    Report(name,"unavailable");
                    failures.Add(DisplayProvider(name)+" · "+config["route_unavailable"]);
                    continue;
                }
                for(int i=0;i<pending.Length&&!closed;i++){
                    int number=pending[i];
                    progress=MoviePage?config["series_progress"]:config["episode_label"]+" "+number+"   ·   "+(i+1)+" / "+pending.Length;
                    hint.Text=DisplayProvider(name)+"   ·   "+track+"   ·   "+progress;
                    ShowProgress(hint.Text,i,pending.Length);
                    deniedCode=probeFailure="";
                    playbackError=limitMiss=false;
                    Media media=null;
                    try{media=await FindEpisode(state.kind,number,track,season,used);}catch(Exception){}
                    if(closed)return ready;
                    if(media!=null && used.Add(media.url)){
                        media.provider=name;
                        media.movie=MoviePage;
                        media.playerKind=site;
                        media.voice=voice;
                        media.remaining=routes.Skip(pass+1).ToArray();
                        ready.Add(media);
                        Report(name,"verified");
                        continue;
                    }
                    if(probeFailure=="tls"){
                        Console.WriteLine("TLS_ERROR");
                        routeFailure=config["route_tls"];
                        return ready;
                    }
                    string reason=deniedCode!=""?"denied":limitMiss?"quality":probeFailure!=""?probeFailure:
                        !state.episodes.Contains(number)?"unavailable":"playback";
                    Report(name,reason);
                    string note=deniedCode!=""?DenialMessage(deniedCode):config["route_"+reason];
                    failures.Add(DisplayProvider(name)+" · "+note);
                    if(deniedCode!=""||playbackError)break;
                }
            }
            if(failures.Count>0)routeFailure=String.Join("\n",failures.Distinct().Take(4));
            return ready;
        }finally{
            if(!closed){core.IsMuted=wasMuted;web.Enabled=true;}
        }
    }
}
