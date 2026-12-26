using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

internal sealed partial class Player
{
    Button seriesButton, sourceButton;
    Color surface, muted, accent, edge;
    string DefaultHint { get { return config[catalogue == null ? "player_hint" : "series_hint"]; } }

    // Keep the network details in the menu. Show only the active rendition here.
    class BarButton : Button {
        public Color Border;
        public bool IsList, Compact, IsToggle, IsOn;
        public override Size GetPreferredSize(Size proposedSize) {
            if(!IsToggle)return base.GetPreferredSize(proposedSize);
            return new Size(TextRenderer.MeasureText(Text,Font).Width+68,40);
        }
        public int Radius = 9;
        protected override void OnPaint(PaintEventArgs e) {
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            var parentColor = Parent == null ? BackColor : Parent.BackColor;
            g.Clear(parentColor);
            int d=Radius*2, w=Width-1, h=Height-1;
            if (w<d || h<d) return;
            using(var shape=new GraphicsPath()) {
                shape.AddArc(0,0,d,d,180,90); shape.AddArc(w-d,0,d,d,270,90);
                shape.AddArc(w-d,h-d,d,d,0,90); shape.AddArc(0,h-d,d,d,90,90); shape.CloseFigure();
                var bg = Enabled ? BackColor : parentColor;
                using(var brush=new SolidBrush(bg)) g.FillPath(brush,shape);
                if(Enabled && ClientRectangle.Contains(PointToClient(Cursor.Position)))
                    using(var brush=new SolidBrush(Color.FromArgb(24,ForeColor)))g.FillPath(brush,shape);
                using(var pen=new Pen(Focused && ShowFocusCues ? ForeColor : Border))g.DrawPath(pen,shape);
            }
            var bounds = Rectangle.Inflate(ClientRectangle,Compact?-2:-12,0);
            if(IsToggle){
                int y=Height/2;
                using(var brush=new SolidBrush(IsOn?Color.FromArgb(10,132,119):Color.Gray)){
                    g.FillEllipse(brush,12,y-8,16,16);
                    g.FillEllipse(brush,24,y-8,16,16);
                    g.FillRectangle(brush,20,y-8,12,16);
                }
                g.FillEllipse(Brushes.White,IsOn?26:14,y-6,12,12);
                bounds.X+=32;
                bounds.Width-=32;
            }
            if(IsList) {
                bounds.Width-=22;
                int x=Width-22, y=Height/2;
                using(var pen=new Pen(ForeColor,1.5f))
                    g.DrawLines(pen,new[]{new Point(x-5,y-2),new Point(x,y+3),new Point(x+5,y-2)});
            }
            TextRenderer.DrawText(g,Text,Font,bounds,Enabled? ForeColor : SystemColors.GrayText,
                TextFormatFlags.VerticalCenter|TextFormatFlags.NoPrefix|TextFormatFlags.EndEllipsis|
                TextFormatFlags.SingleLine|(IsList?TextFormatFlags.Left:TextFormatFlags.HorizontalCenter));
        }
    }

    // The default menu draws a white icon gutter and ignores the window palette.
    sealed class TrackRow:ToolStripMenuItem {
        public string CountLabel;
        public bool Heading;
    }

    sealed class MenuStyle : ToolStripProfessionalRenderer {
        readonly Player owner;
        public MenuStyle(Player owner) {
            this.owner=owner;
            RoundedEdges=false;
        }
        protected override void OnRenderToolStripBackground(ToolStripRenderEventArgs e) {
            e.Graphics.Clear(owner.surface);
        }
        protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e) {
            using(var pen=new Pen(owner.edge))e.Graphics.DrawRectangle(pen,0,0,e.ToolStrip.Width-1,e.ToolStrip.Height-1);
        }
        protected override void OnRenderSeparator(ToolStripSeparatorRenderEventArgs e) {
            using(var pen=new Pen(owner.edge))e.Graphics.DrawLine(pen,12,e.Item.Height/2,e.Item.Width-12,e.Item.Height/2);
        }
        protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e) {
            var item=(ToolStripMenuItem)e.Item;
            var g=e.Graphics;
            var row=item as TrackRow;
            if(row!=null && row.Heading){
                using(var brush=new SolidBrush(owner.BackColor))g.FillRectangle(brush,0,0,item.Width,item.Height);
                return;
            }
            if(item.Selected||item.Checked) {
                using(var brush=new SolidBrush(Color.FromArgb(item.Selected?38:22,owner.accent)))
                    g.FillRectangle(brush,4,1,item.Width-8,item.Height-2);
            }
            if(!item.Checked)return;
            int x=item.Width-22,y=item.Height/2;
            g.SmoothingMode=SmoothingMode.AntiAlias;
            using(var pen=new Pen(owner.accent,2))
                g.DrawLines(pen,new[]{new Point(x-6,y),new Point(x-2,y+4),new Point(x+6,y-5)});
        }
        protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e) {
            var item=(ToolStripMenuItem)e.Item;
            var row=item as TrackRow;
            int reserve=56;
            Color color=item.Checked?owner.accent:owner.ForeColor;
            if(row!=null){
                reserve=150;
                if(row.Heading)color=owner.muted;
                TextRenderer.DrawText(e.Graphics,row.CountLabel,item.Font,new Rectangle(item.Width-140,0,98,item.Height),
                    item.Checked?owner.accent:owner.muted,TextFormatFlags.Right|TextFormatFlags.VerticalCenter|
                    TextFormatFlags.SingleLine|TextFormatFlags.EndEllipsis);
            }
            TextRenderer.DrawText(e.Graphics,item.Text,item.Font,new Rectangle(15,0,item.Width-reserve,item.Height),
                color,TextFormatFlags.Left|TextFormatFlags.VerticalCenter|
                TextFormatFlags.SingleLine|TextFormatFlags.EndEllipsis|TextFormatFlags.NoPrefix);
        }
    }

    ContextMenuStrip OptionsMenu(int width) {
        var menu=new ContextMenuStrip {Font=Font,BackColor=surface,ForeColor=ForeColor,ShowImageMargin=false,
            ShowCheckMargin=false,Renderer=new MenuStyle(this),MinimumSize=new Size(width,0),
            MaximumSize=new Size(width,0),Padding=new Padding(1,5,1,5)};
        menu.ItemAdded+=delegate(object sender,ToolStripItemEventArgs e){
            if(e.Item is ToolStripMenuItem){
                e.Item.AutoSize=false;
                var row=e.Item as TrackRow;
                e.Item.Size=new Size(width-2,row==null?40:row.Heading?31:35);
            }
        };
        menu.Closed+=delegate {if(!closed)BeginInvoke(new System.Action(menu.Dispose));};
        return menu;
    }

    ToolStripMenuItem Option(string label,bool chosen) {
        return new ToolStripMenuItem(label){Checked=chosen,Padding=new Padding(14,9,40,9)};
    }

    Button Action(string key,bool primary) {
        var b=new BarButton {Text=config[key], UseMnemonic=false, AutoSize=true, FlatStyle=FlatStyle.Flat,
            Font=new Font("Segoe UI Semibold",10), Padding=new Padding(12,2,12,2),
            BackColor=primary ? Color.FromArgb(10,117,105) : surface, Border=primary?Color.FromArgb(10,117,105):edge,
            ForeColor=primary?Color.White:ForeColor, MinimumSize=new Size(0,40),
            Anchor=AnchorStyles.Left|AnchorStyles.Right, Cursor=Cursors.Hand, Margin=new Padding(4,0,4,0)};
        b.FlatAppearance.BorderSize=0;
        return b;
    }

    void BuildBar(bool light) {
        surface=light ? Color.White : Color.FromArgb(35,38,45);
        muted=light ? Color.FromArgb(72,83,101) : Color.FromArgb(170,181,198);
        edge=light ? Color.FromArgb(207,215,221) : Color.FromArgb(59,65,77);
        accent=light ? Color.Teal : Color.FromArgb(95,221,193);
        var bar=new TableLayoutPanel {Dock=DockStyle.Bottom, Height=84, Padding=new Padding(16,10,14,10),
            RowCount=1,ColumnCount=3,BackColor=BackColor};
        bar.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        bar.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        bar.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        sourceButton=new Button { FlatStyle=FlatStyle.Flat, Dock=DockStyle.Fill, Cursor=Cursors.Hand,
            AccessibleName=config["source_streams"], Margin=new Padding(0,0,14,0) };
        sourceButton.FlatAppearance.BorderSize=0;
        sourceButton.Paint+=DrawSource;
        sourceButton.Click+=SourceMenu;
        choose=Action("download_with_options",false);
        download=Action("download_now",true);
        choose.Enabled=download.Enabled=false;
        choose.Click+=ConfirmStream;
        download.Click+=ConfirmStream;
        bar.Controls.Add(sourceButton);
        bar.Controls.Add(choose);
        bar.Controls.Add(download);
        bar.Paint+=(s,e)=>{using(var p=new Pen(edge))e.Graphics.DrawLine(p,0,0,bar.Width,0);};
        Controls.Add(web);
        Controls.Add(bar);

        var top=new TableLayoutPanel {Dock=DockStyle.Top,Height=66,Padding=new Padding(16,6,14,6),
            RowCount=1, ColumnCount=4};
        top.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        for(int i=0;i<3;i++)top.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        hint=new Label {Dock=DockStyle.Fill, UseMnemonic=false, Text=DefaultHint, TextAlign=ContentAlignment.MiddleLeft,
            ForeColor=muted,Padding=new Padding(0,0,8,0),AutoEllipsis=true};
        seriesButton=Action("series_button",false);
        seriesButton.ForeColor=accent;
        seriesButton.Visible=false;
        seriesButton.Click+=ChooseSeries;
        maximum=Action("player_max",false);
        maximum.Padding=new Padding(36,2,12,2);
        ((BarButton)maximum).IsToggle=true;
        ((BarButton)maximum).IsOn=highest;
        maximum.Dock=DockStyle.None;
        maximum.Anchor=AnchorStyles.Left;
        maximum.Margin=new Padding(6,0,14,0);
        maximum.Click+=delegate {
            highest=!highest;
            ((BarButton)maximum).IsOn=highest;
            maximum.Invalidate();
            manualSelection=false;
            maximum.Text=config["player_max"];
            Selected=null;
        };
        var cancel=Action("cancel",false);
        cancel.Click+=delegate {Close();};
        top.Controls.Add(hint);
        top.Controls.Add(seriesButton);
        top.Controls.Add(maximum);
        top.Controls.Add(cancel);
        Controls.Add(top);
    }

    void DrawSource(object sender, PaintEventArgs e) {
        var g=e.Graphics;
        var item=Selected;
        int mid=sourceButton.Height/2;
        string first,second;
        if(collecting) {
            first=config["series_progress"];
            second=progress;
        } else if(item==null) {
            first=streams.Count>0 ? config["choose_stream"] : config["player_wait"];
            second=config["source_streams"];
        } else {
            first=item.playbackHeight>0 ? item.playbackWidth+" × "+item.playbackHeight :
                item.bestHeight>0 ? (item.multiQuality?"↑ ":"")+item.bestHeight+"p" : config["video_found"];
            if(item.seconds>0) first+="    "+TimeSpan.FromSeconds(item.seconds).ToString(item.seconds<3600?@"mm\:ss":@"h\:mm\:ss");
            second=new Uri(item.url).Host+"   ·   "+(item.hls?"HLS":item.priority==1?"DASH":config["stream_label"]);
        }
        var flags=TextFormatFlags.Left|TextFormatFlags.VerticalCenter|TextFormatFlags.EndEllipsis|
            TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix;
        int width=Math.Max(sourceButton.Width-50,1);
        using(var font=new Font("Segoe UI Semibold",11)) {
            TextRenderer.DrawText(g,first,font,new Rectangle(16,mid-24,width,25),ForeColor,flags);
            TextRenderer.DrawText(g,second,Font,new Rectangle(16,mid,width,23),muted,flags);
        }
        g.SmoothingMode=SmoothingMode.AntiAlias;
        using(var pen=new Pen(item!=null||collecting?accent:muted,3)) g.DrawLine(pen,3,mid-17,3,mid+17);
        int x=sourceButton.Width-17;
        using(var pen=new Pen(muted,2))g.DrawLines(pen,new[]{new Point(x-5,mid-2),new Point(x,mid+3),new Point(x+5,mid-2)});
    }

    void SourceMenu(object sender,EventArgs args) {
        if(probing||collecting)return;
        var menu=OptionsMenu(Math.Max(420,sourceButton.Width));
        foreach(object row in streams) {
            var item=row as Media;
            if(item==null)continue;
            var entry=Option(item.label,Selected==item);
            entry.Click+=delegate {
                if(streams.Contains(item)){manualSelection=true;Selected=item;}
            };
            menu.Items.Add(entry);
        }
        if(menu.Items.Count>0)menu.Items.Add(new ToolStripSeparator());
        var reset=Option(config["reset_streams"],false);
        reset.Click+=delegate { ResetStreams(); };
        menu.Items.Add(reset);
        sourceMenuOpen=true;
        menu.Closed+=delegate {sourceMenuOpen=false;};
        menu.Show(sourceButton,new Point(0,0),ToolStripDropDownDirection.AboveRight);
    }
}
