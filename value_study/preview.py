"""A transient child of the paint canvas. No layer, document or undo changes."""
from queue import Empty, SimpleQueue
from threading import Event
from krita import Krita
from .processing import C,G,W,aspect,transform,dims

E = C.QEvent.Type
K = getattr(C.Qt,'Key',C.Qt)
Attr = getattr(C.Qt,'WidgetAttribute',C.Qt)


def canvas_widget(main):
    mdi = main.findChild(W.QMdiArea)
    sub = mdi.activeSubWindow() if mdi else None
    root = sub or main
    widgets = [w for w in root.findChildren(W.QWidget)
               if w.isVisible() and w.width()>1 and w.height()>1]
    matches = [w for w in widgets if any(w.inherits(name) for name in
               ('KisOpenGLCanvas2','KisQPainterCanvas','KisCanvasWidget'))]
    if not matches:
        matches = [w for w in widgets if w.inherits('QOpenGLWidget') or
                   'canvas' in w.metaObject().className().lower() and
                   'dock' not in w.metaObject().className().lower()]
    if matches:
        return max(matches,key=lambda w:w.width()*w.height()),True
    # Some builds expose only a generic QWidget for the drawing area.
    if sub and sub.widget():
        return sub.widget(),False
    if main.centralWidget():
        return main.centralWidget(),False
    raise RuntimeError('No canvas found. Open a document in a normal Krita window.')


class Overlay(W.QWidget):
    def __init__(self,parent,image,matrix):
        # A sibling covers the GL surface even if the canvas repaints itself.
        host=parent.parentWidget() or parent
        super().__init__(host)
        self.setAttribute(Attr.WA_TransparentForMouseEvents)
        self.setAttribute(Attr.WA_NoSystemBackground)
        self.setGeometry(parent.rect() if host==parent else parent.geometry())
        self.image,self.matrix = image,matrix

    def paintEvent(self,event):
        painter = G.QPainter(self)
        try:
            painter.setTransform(self.matrix)
            painter.drawImage(0,0,self.image)
        finally:
            painter.end()


class Preview(C.QObject):
    def __init__(self,main,worker,dock_type):
        super().__init__(main)
        self.main,self.worker,self.dock_type = main,worker,dock_type
        self.canvas = self.layer = self.stop = self.queue = None
        self.quick = self.shared = self.sample = None
        self.poll = C.QTimer(self)
        self.poll.timeout.connect(self.collect)
        self.actions = {}
        W.QApplication.instance().installEventFilter(self)

    def trigger(self,action,mode):
        if self.canvas is not None:
            self.clear()
            return
        try:
            win=Krita.instance().activeWindow()
            doc=Krita.instance().activeDocument()
            if not win or not doc or win.qwindow()!=self.main:
                return
            view=win.activeView()
            canvas,identified=canvas_widget(self.main)
            dock=next((d for d in self.main.findChildren(W.QDockWidget)
                       if isinstance(d,self.dock_type)),None)
            edge,mode,groups,fixed=256,1,3,0
            if dock is not None:
                mode,groups,fixed=dock.mode.currentIndex(),dock.groups.value(),dock.palette.currentIndex()
                if not dock.full.isChecked():
                    edge=min(edge,dock.edge.value())
            self.canvas=canvas
            whole=identified and hasattr(view,'flakeToImageTransform') and hasattr(view,'flakeToCanvasTransform')
            if whole:
                inverse,ok=view.flakeToImageTransform().inverted()
                if not ok:
                    raise RuntimeError('Invalid canvas transform.')
                self.matrix=inverse*view.flakeToCanvasTransform()
                self.width,self.height=doc.width(),doc.height()
                if not self.matrix.mapRect(C.QRectF(0,0,self.width,self.height)).intersects(C.QRectF(canvas.rect())):
                    raise RuntimeError('The canvas transform is outside the visible view.')
                if dock is not None:
                    if not dock.capture():
                        raise RuntimeError(dock.status.text())
                    if dock.study is not None:
                        self.show_image(dock.study)
                        return
                    source=dock.source
                    self.shared=(dock,source)
                    # Only compute a quick pass when the shared result is expensive.
                    if dock.params[0]<=edge or dock.cache.get('mode')==mode:
                        self.poll.start(16)
                        return
                else:
                    source=doc.projection(0,0,self.width,self.height)
            else:
                # A viewport grab may include margins and a different crop, so it
                # cannot safely use the full document's histogram or coordinate map.
                self.matrix=G.QTransform()
                self.width,self.height=canvas.width(),canvas.height()
                source=(canvas.grabFramebuffer() if hasattr(canvas,'grabFramebuffer')
                        else canvas.grab().toImage())
            if source.isNull():
                raise RuntimeError('No pixels available.')
            w,h=dims(self.width,self.height,edge)
            sample=source.scaled(w,h,aspect.IgnoreAspectRatio,transform.SmoothTransformation)
            sample.setDevicePixelRatio(1)
            params=(max(w,h),mode,groups,fixed)
            cache={}
            if self.quick is not None and self.quick[0]==sample:
                previous,cache,image=self.quick[1:]
                if previous==params:
                    self.show_image(image)
                    if self.shared:
                        self.poll.start(30)
                    return
            self.sample=(sample,params)
            self.stop,self.queue=Event(),SimpleQueue()
            job=self.worker(sample,params,cache,self.stop,self.queue)
            C.QThreadPool.globalInstance().start(job)
            self.poll.start(16)
        except Exception as exc:
            self.error(exc)

    def show_image(self,image):
        matrix=G.QTransform.fromScale(self.width/image.width(),self.height/image.height())*self.matrix
        previous=self.layer
        self.layer=Overlay(self.canvas,image,matrix)
        self.layer.show()
        self.layer.raise_()
        if previous is not None:
            previous.hide()
            previous.deleteLater()

    def error(self,exc):
        self.clear()
        message='Value Study — '+str(exc)
        self.main.statusBar().showMessage(message,8000)
        W.QToolTip.showText(G.QCursor.pos(),message,self.main)

    def collect(self):
        try:
            if self.canvas is None or not self.canvas.isVisible():
                self.clear()
                return
            if self.shared:
                dock,source=self.shared
                if dock.source is not source:
                    self.clear()
                    return
                if dock.study is not None:
                    self.poll.stop()
                    self.cancel_quick()
                    self.shared=None
                    self.show_image(dock.study)
                    return
                if dock.stop is None and not dock.pending.isActive():
                    self.error(dock.status.text())
                    return
            while self.queue is not None:
                kind,data=self.queue.get_nowait()
                if kind=='progress':
                    continue
                if kind=='error':
                    raise RuntimeError(data)
                self.quick=(*self.sample,data[0],data[1])
                self.cancel_quick()
                self.show_image(data[1])
                if not self.shared:
                    self.poll.stop()
                return
        except Empty:
            pass
        except Exception as exc:
            self.error(exc)

    def cancel_quick(self):
        if self.stop is not None:
            self.stop.set()
        self.stop=self.queue=self.sample=None

    def clear(self):
        self.poll.stop()
        self.cancel_quick()
        self.shared=None
        old=self.layer
        self.layer=self.canvas=None
        if old is not None:
            try:
                old.hide()
                old.deleteLater()
            except RuntimeError:
                pass

    def eventFilter(self,obj,event):
        t = event.type()
        if self.canvas is None:
            return False
        if t==E.KeyPress and event.key()==K.Key_Escape:
            self.clear()
            return True
        elif (t in (E.ApplicationDeactivate,E.MouseButtonPress,E.TabletPress,E.Wheel,
                    E.TouchBegin,E.NativeGesture) or
              (obj is self.main and t==E.WindowDeactivate) or
              (obj is self.canvas and t in (E.Hide,E.Resize,E.Close))):
            self.clear()
        elif t==E.Shortcut and obj not in self.actions.values():
            self.clear()
        return False
