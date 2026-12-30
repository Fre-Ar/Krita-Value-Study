"""Distribution views share the same quantization boundaries and histogram."""
import math
from bisect import bisect_right
from .processing import C,G,W,align

def area(x):
    return ('<0.1%' if 0<x<0.05 else '%.1f%%'%x)

def grey(v):
    n=round(v)
    return G.QColor(n,n,n)


class Chart(W.QWidget):
    def __init__(self,owner,pie):
        super().__init__()
        self.owner,self.pie=owner,pie
        self.setMinimumSize(100 if pie else 170,105)
        self.setMouseTracking(True)
        self.plot=None
        self.hits=[]
        self.picked=-1

    def paintEvent(self,event):
        p=G.QPainter(self)
        self.hits=[]
        self.plot=None
        try:
            if not self.owner.rows:
                return
            self.ink=self.palette().text().color()
            self.line=self.palette().mid().color()
            if self.pie:
                self.draw_pie(p)
            else:
                self.draw_hist(p)
        finally:
            p.end()

    def draw_pie(self,p):
        p.setRenderHint(getattr(G.QPainter,'RenderHint',G.QPainter).Antialiasing)
        d=min(self.width(),self.height())-10
        r=C.QRectF((self.width()-d)/2,(self.height()-d)/2,d,d)
        start=0
        for i,(mean,share) in enumerate(self.owner.rows):
            end=start+share*3.6
            path=G.QPainterPath()
            if len(self.owner.rows)==1:
                path.addEllipse(r)
            else:
                path.moveTo(r.center())
                path.arcTo(r,90-start,start-end)
                path.closeSubpath()
            p.fillPath(path,grey(mean))
            p.setPen(G.QPen(self.line,0.7))
            p.drawPath(path)
            self.hits.append(path)
            text=area(share)
            tw=p.fontMetrics().horizontalAdvance(text)+4
            if (share>90 and d>tw+10) or (share<=90 and math.sin(math.pi*min(share,50)/100)*d*.61>tw and d*.38>tw+3):
                a=math.radians((start+end)/2)
                radius=0 if share>90 else d*.31
                x=r.center().x()+radius*math.sin(a)
                y=r.center().y()-radius*math.cos(a)
                p.setPen(G.QColor('white' if mean<120 else 'black'))
                p.drawText(C.QRectF(x-tw/2,y-12,tw,24),align.AlignCenter,text)
            start=end
        if 0<=self.picked<len(self.hits):
            p.setPen(G.QPen(self.palette().highlight().color(),3))
            p.drawPath(self.hits[self.picked])

    def draw_hist(self,p):
        o=self.owner
        fm=p.fontMetrics()
        fh=fm.height()+3
        left=fm.horizontalAdvance('100%')+6
        r=C.QRectF(left,fh/2,self.width()-left-22,self.height()-fh*1.6)
        self.plot=r
        data=self.bars()
        peak=max(v for _,_,v,_ in data)
        scale=min(100,math.ceil(peak/(10 if peak>20 else 1))*(10 if peak>20 else 1))
        base=r.bottom()
        for frac in [0,.5,1]:
            y=base-frac*r.height()
            p.setPen(self.line)
            p.drawLine(C.QPointF(left,y),C.QPointF(r.right(),y))
            p.setPen(self.ink)
            p.drawText(C.QRectF(0,y-fh/2,left-5,fh),align.AlignRight|align.AlignVCenter,'%g%%'%(scale*frac))
        for lo,hi,value,i in data:
            if not value:
                continue
            x=left+r.width()*lo/256
            width=r.width()*(hi-lo)/256
            h=r.height()*value/scale
            rect=C.QRectF(x,base-h,max(1,width),h)
            p.fillRect(rect,grey(o.rows[i][0]))
            if o.by_group.isChecked() and width>3:
                p.setPen(self.line)
                p.drawRect(rect)
                label=area(value)
                if width>fm.horizontalAdvance(label)+4 and h>=fh:
                    p.setPen(G.QColor('white' if o.rows[i][0]<120 else 'black'))
                    p.drawText(rect,align.AlignCenter,label)
                elif width>fm.horizontalAdvance(label)+4 and h+fh<r.height():
                    p.setPen(self.ink)
                    p.drawText(C.QRectF(x,rect.top()-fh,width,fh),align.AlignCenter,label)
        if 0<=self.picked<len(o.rows):
            i=self.picked
            p.setPen(G.QPen(self.palette().highlight().color(),2))
            p.drawRect(C.QRectF(left+r.width()*o.edges[i]/256,r.top(),
                                r.width()*(o.edges[i+1]-o.edges[i])/256,r.height()))
        ticks=4 if r.width()>205 else 2
        p.setPen(self.ink)
        for j in range(ticks+1):
            x=left+r.width()*j/ticks
            text=('%g%%'%(100*j/ticks) if o.percent else str(round(255*j/ticks)))
            p.drawText(C.QRectF(x-24,base+1,48,fh),align.AlignCenter,text)

    def bars(self):
        o=self.owner
        if o.by_group.isChecked():
            return [(o.edges[i],o.edges[i+1],share,i) for i,(_,share) in enumerate(o.rows)]
        return [(v,v+1,100*o.hist.get(v,0)/o.total,bisect_right(o.edges,v)-1) for v in range(256)]

    def locate(self,point):
        if self.pie:
            return next(((i,None) for i,path in enumerate(self.hits) if path.contains(point)),(-1,None))
        if self.plot and self.plot.contains(point):
            v=min(255,int((point.x()-self.plot.left())*256/self.plot.width()))
            return bisect_right(self.owner.edges,v)-1,v
        return -1,None

    def mouseMoveEvent(self,event):
        o=self.owner
        i,v=self.locate(C.QPointF(event.pos()))
        if 0<=i<len(o.rows):
            text=o.description(i)
            if v is not None and not o.by_group.isChecked():
                text='Value %s   ·   %.3f%%\n'%(o.value(v),100*o.hist.get(v,0)/o.total)+text
            W.QToolTip.showText(self.mapToGlobal(event.pos()),text,self)
        else:
            W.QToolTip.hideText()

    def mousePressEvent(self,event):
        i,_=self.locate(C.QPointF(event.pos()))
        self.owner.select(i)
class Distribution(W.QTabWidget):
    def __init__(self):
        super().__init__()
        self.rows=[]
        self.edges=[]
        self.percent=False
        self.table=W.QTextBrowser()
        self.table.setOpenLinks(False)
        self.addTab(self.table,'Table')
        self.histogram=Chart(self,False)
        self.by_group=W.QCheckBox('One bar per group')
        self.by_group.setToolTip('Each bar spans its range. Height is the group’s share of pixels.')
        self.by_group.setChecked(True)
        self.by_group.toggled.connect(lambda _: self.histogram.update())
        self.page('Histogram',self.histogram,self.by_group)
        self.pie=Chart(self,True)
        self.addTab(self.pie,'Pie')
        self.table.anchorClicked.connect(lambda url:self.select(int(url.path())))
        self.setMinimumHeight(165)
        self.setSizePolicy(getattr(W.QSizePolicy,'Policy',W.QSizePolicy).Expanding,
                           getattr(W.QSizePolicy,'Policy',W.QSizePolicy).Expanding)

    def page(self,title,chart,control):
        page=W.QWidget()
        layout=W.QVBoxLayout(page)
        layout.setContentsMargins(3,3,3,3)
        layout.setSpacing(2)
        layout.addWidget(chart,3)
        layout.addWidget(control)
        self.addTab(page,title)

    def clear(self):
        self.rows=[]
        self.edges=[]
        self.table.clear()
        for chart in (self.histogram,self.pie):
            chart.picked=-1
            chart.hits=[]
            chart.plot=None
            chart.update()

    def value(self,x,mean=False):
        if self.percent:
            return '%.1f%%'%(x/2.55)
        return ('%.1f'%x if mean else str(x))

    def fields(self,i):
        mean,share=self.rows[i]
        return (self.value(self.edges[i])+'–'+self.value(self.edges[i+1]-1),
                self.value(mean,True),area(share))

    def description(self,i):
        return 'Range %s\nMean %s   ·   Area %s'%self.fields(i)

    def select(self,i):
        if not 0<=i<len(self.rows):
            i=-1
        for chart in (self.histogram,self.pie):
            chart.picked=i
            chart.update()
        self.render_table()

    def units(self,index):
        self.percent=bool(index)
        self.render_table()
        self.histogram.update()
        self.pie.update()

    def load(self,cuts,rows,hist):
        self.edges=[0]+cuts+[256]
        self.rows=rows
        self.hist=hist
        self.total=sum(hist.values())
        self.select(-1)

    def render_table(self):
        if not self.rows:
            return
        ink=self.palette().text().color().name()
        html='<table width="100%" cellpadding="2" cellspacing="1"><tr><th>Range</th><th>Mean</th><th>Area</th></tr>'
        for i,(mean,share) in enumerate(self.rows):
            html+='<tr>'
            for n,label in enumerate(self.fields(i)):
                fg=ink
                bg=''
                if n==0:
                    fg='white' if mean<120 else 'black'
                    bg=' bgcolor="'+grey(mean).name()+'"'
                if i==self.pie.picked:
                    label='<b>› '+label+'</b>' if n==0 else '<b>'+label+'</b>'
                html+='<td align="center"%s><a href="%d" style="text-decoration:none;color:%s">%s</a></td>'%(bg,i,fg,label)
            html+='</tr>'
        scroll=self.table.verticalScrollBar()
        old=scroll.value()
        self.table.setHtml(html+'</table>')
        scroll.setValue(old)
