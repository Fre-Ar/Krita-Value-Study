"""Krita docker and menu. Snapshot on the UI thread, compute in Qt's thread pool."""
from .charts import Distribution
from queue import SimpleQueue, Empty
from threading import Event
from krita import Krita, DockWidget, Extension
from .processing import C,G,W,align,aspect,transform,compute,grey_image,dims,add_layer


class Worker(C.QRunnable):
    def __init__(self, source, params, cache, stop, messages):
        super().__init__()
        self.args = (source,params,cache)
        self.stop,self.messages = stop,messages
        self.progress = -1

    def report(self, percent):
        if self.stop.is_set():
            raise InterruptedError()
        if int(percent) != self.progress:
            self.progress = int(percent)
            self.messages.put(('progress',self.progress))

    def run(self):
        try:
            result = compute(*self.args,self.report)
            self.messages.put(('done',result))
        except InterruptedError:
            pass
        except Exception as exc:
            self.messages.put(('error',repr(exc)))


def document_id(doc):
    return str(doc.rootNode().uniqueId().toString()),doc.width(),doc.height()


class Grip(W.QLabel):
    """A drag handle while embedded. The detached panel has a native title bar."""
    def __init__(self,owner):
        super().__init__('⠿  Value Study settings')
        self.owner=owner
        self.origin=None
        self.setCursor(getattr(C.Qt,'CursorShape',C.Qt).OpenHandCursor)
        self.setToolTip('Drag out or double-click to float the settings. Close the floating panel to rejoin.')
        self.setMargin(4)
        self.setStyleSheet('background: palette(alternate-base); font-weight: bold;')

    def mousePressEvent(self,event):
        if event.button()==getattr(C.Qt,'MouseButton',C.Qt).LeftButton:
            self.origin=event.globalPosition().toPoint() if hasattr(event,'globalPosition') else event.globalPos()

    def mouseMoveEvent(self,event):
        if self.origin is None:
            return
        pt=event.globalPosition().toPoint() if hasattr(event,'globalPosition') else event.globalPos()
        if (pt-self.origin).manhattanLength()>=W.QApplication.startDragDistance():
            self.origin=None
            self.owner.detach_settings()
            dock=self.owner.external
            dock.move(pt-C.QPoint(dock.width()//2,12))
            handle=dock.windowHandle()
            if handle and hasattr(handle,'startSystemMove'):
                handle.startSystemMove()

    def mouseDoubleClickEvent(self,event):
        self.origin=None
        self.owner.detach_settings()

    def mouseReleaseEvent(self,event):
        self.origin=None


class SettingsDock(W.QDockWidget):
    def closeEvent(self,event):
        super().closeEvent(event)
        if event.isAccepted() and not W.QApplication.closingDown():
            self.owner.attach_settings()


class StudyDock(DockWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Value Study')
        self.source = self.study = self.key = self.stop = None
        self.cache = {}
        self.grey = None
        self.rows = []
        self.pending = C.QTimer(self)
        self.pending.setSingleShot(True)
        self.pending.timeout.connect(self.start)
        self.poll = C.QTimer(self)
        self.poll.timeout.connect(self.collect)
        self.recheck = C.QTimer(self)
        self.recheck.setSingleShot(True)
        self.recheck.timeout.connect(self.sync)
        body = W.QWidget(self)
        self.setWidget(body)
        layout = W.QVBoxLayout(body)
        layout.setContentsMargins(7,6,7,6)
        layout.setSpacing(5)
        self.stack = layout
        self.external = None
        self.panel = W.QWidget()
        panel_layout = W.QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(0,0,0,0)
        panel_layout.setSpacing(4)
        layout.addWidget(self.panel,3)
        top = W.QHBoxLayout()
        panel_layout.addLayout(top)
        self.refresh = W.QPushButton('Refresh')
        self.refresh.setToolTip('Take a fresh snapshot of all visible layers')
        self.refresh.clicked.connect(self.capture)
        top.addWidget(self.refresh)
        top.addStretch()
        views=W.QHBoxLayout()
        views.setSpacing(2)
        panel_layout.addLayout(views)
        self.views=[]
        for name in ('Original','Greyscale','Grouped'):
            button=W.QCheckBox(name)
            button.setChecked(name=='Grouped')
            button.setToolTip('Checked means visible. Keep at least one preview selected.')
            button.toggled.connect(self.view_changed)
            self.views.append(button)
            views.addWidget(button,1)
        self.pic = W.QLabel('Open an illustration')
        policy = getattr(W.QSizePolicy,'Policy',W.QSizePolicy)
        self.pic.setSizePolicy(policy.Ignored,policy.Ignored)
        self.pic.setMinimumSize(140,90)
        self.pic.setAlignment(align.AlignCenter)
        self.pic.setStyleSheet('background: #373737; color: #eee;')
        self.pic.installEventFilter(self)
        panel_layout.addWidget(self.pic,1)
        self.grip=Grip(self)
        layout.addWidget(self.grip)
        self.controls=W.QWidget()
        layout.addWidget(self.controls,3)
        layout=W.QVBoxLayout(self.controls)
        layout.setContentsMargins(2,2,2,2)
        layout.setSpacing(4)
        grid = W.QGridLayout()
        layout.addLayout(grid)
        self.groups = W.QSpinBox()
        self.groups.setRange(2,10)
        self.groups.setValue(3)
        self.edge = W.QSpinBox()
        self.edge.setRange(1,320)
        self.edge.setValue(320)
        self.edge.setSuffix(' px')
        self.edge.setKeyboardTracking(False)
        self.full = W.QCheckBox('Original')
        self.custom_edge = 320
        self.full.toggled.connect(self.change_size)
        self.full.setChecked(True)
        self.mode = W.QComboBox()
        self.mode.addItems(['None','Edge-aware','Soft blur'])
        self.mode.setCurrentIndex(1)
        self.palette = W.QComboBox()
        self.palette.addItems(['Group means','Fixed contrast'])
        self.palette.setToolTip('Group means preserves measured brightness. Fixed contrast assigns standard greys to make the shapes easier to compare. Group boundaries stay the same.')
        for i,(name,field) in enumerate([('Groups',self.groups),('Long edge',self.edge),
                                         ('Smoothing',self.mode),('Greys',self.palette)]):
            grid.addWidget(W.QLabel(name),i,0)
            grid.addWidget(field,i,1,1,1 if i==1 else 2)
        grid.addWidget(self.full,1,2)
        self.groups.valueChanged.connect(self.schedule)
        self.edge.valueChanged.connect(self.schedule)
        self.full.toggled.connect(self.schedule)
        self.mode.currentIndexChanged.connect(self.schedule)
        self.palette.currentIndexChanged.connect(self.schedule)
        self.stats = Distribution()
        self.units = W.QButtonGroup(self)
        grid.addWidget(W.QLabel('Value labels'),4,0)
        pair=W.QHBoxLayout()
        pair.setSpacing(2)
        grid.addLayout(pair,4,1,1,2)
        for i,name in enumerate(('0–255','0–100%')):
            unit=W.QToolButton()
            unit.setText(name)
            unit.setCheckable(True)
            unit.setChecked(i==0)
            unit.setSizePolicy(policy.Expanding,policy.Fixed)
            self.units.addButton(unit,i)
            unit.clicked.connect(lambda checked,n=i:self.stats.units(n))
            pair.addWidget(unit)
        layout.addWidget(self.stats,3)
        self.status = W.QLabel('Choose Refresh to sample the canvas.')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.progress = W.QProgressBar()
        self.progress.setFixedHeight(12)
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)
        footer = W.QHBoxLayout()
        layout.addLayout(footer)
        self.abort = W.QPushButton('Cancel')
        self.abort.clicked.connect(self.cancel)
        self.abort.hide()
        footer.addWidget(self.abort)
        self.apply = W.QPushButton('Add study layer')
        self.apply.clicked.connect(self.commit)
        self.apply.setEnabled(False)
        footer.addWidget(self.apply,1)
        self.visibilityChanged.connect(self.visibility)

    def eventFilter(self,obj,event):
        if obj is getattr(self,'pic',None) and event.type()==C.QEvent.Type.Resize:
            self.display()
        return super().eventFilter(obj,event)

    def view_changed(self,*args):
        if not any(b.isChecked() for b in self.views):
            self.sender().setChecked(True)
            return
        self.display()

    def detach_settings(self):
        if self.external is not None:
            return
        main=self.parentWidget()
        while main is not None and not isinstance(main,W.QMainWindow):
            main=main.parentWidget()
        if main is None:
            main=Krita.instance().activeWindow().qwindow()
        dock=SettingsDock('Value Study settings',main)
        dock.owner=self
        dock.setObjectName('adaptive_value_settings_panel')
        self.external=dock
        self.grip.hide()
        self.stack.removeWidget(self.controls)
        dock.setWidget(self.controls)
        main.addDockWidget(getattr(C.Qt,'DockWidgetArea',C.Qt).RightDockWidgetArea,dock)
        dock.setFloating(True)
        dock.resize(max(310,self.width()),500)
        dock.show()
        self.controls.show()

    def attach_settings(self):
        dock=self.external
        if dock is None:
            return
        self.external=None
        dock.setWidget(None)
        self.stack.addWidget(self.controls,3)
        self.grip.show()
        self.controls.show()
        dock.hide()
        dock.deleteLater()

    def change_size(self,original):
        self.edge.setDisabled(original)
        if original:
            self.custom_edge = self.edge.value()
        self.edge.setValue(self.edge.maximum() if original else self.custom_edge)

    def visibility(self,shown):
        if shown:
            self.recheck.start(80)

    def canvasChanged(self,canvas):
        if hasattr(self,'recheck'):
            self.recheck.start(100)

    def sync(self):
        doc = Krita.instance().activeDocument()
        if doc is None or self.key != document_id(doc):
            self.reset()
            if doc and (self.isVisible() or self.external is not None):
                self.capture()
            else:
                self.status.setText('Open a document or click Refresh.')

    def reset(self):
        self.halt()
        self.source = self.study = self.key = None
        self.cache = {}
        self.grey = None
        self.apply.setEnabled(False)
        self.pic.clear()
        self.stats.clear()

    def capture(self,*args):
        doc = Krita.instance().activeDocument()
        if not doc:
            self.reset()
            self.status.setText('Open an illustration first.')
            return
        try:
            key = document_id(doc)
            doc.waitForDone()
            source = doc.projection(0,0,doc.width(),doc.height())
            if source.isNull():
                raise RuntimeError('No canvas pixels returned.')
            # Compare pixels in Qt. A dirty flag misses edits to a dirty document.
            if key==self.key and self.source is not None and self.source==source:
                if self.study is not None:
                    self.status.setText('%d × %d px · Unchanged, reused study.' % self.cache['size'])
                elif not self.pending.isActive() and self.stop is None:
                    self.schedule()
                return True
            self.reset()
            self.key,self.source = key,source
            self.edge.setMaximum(max(doc.width(),doc.height()))
            if self.full.isChecked():
                self.edge.setValue(self.edge.maximum())
            self.full.setToolTip('%d × %d px' % (doc.width(),doc.height()))
            self.schedule()
            return True
        except Exception as exc:
            self.reset()
            self.status.setText(str(exc))
            return False

    def halt(self):
        self.pending.stop()
        self.poll.stop()
        if self.stop is not None:
            self.stop.set()
        self.stop = self.messages = None
        self.progress.hide()
        self.abort.hide()

    def cancel(self,*args):
        self.halt()
        self.status.setText('Cancelled. Change a setting or click Refresh.')

    def schedule(self,*args):
        if self.source is None:
            return
        edge = max(self.key[1:]) if self.full.isChecked() else self.edge.value()
        params = (edge,self.mode.currentIndex(),self.groups.value(),self.palette.currentIndex())
        if self.stop is not None and self.running[:2]==params[:2]:
            # Keep expensive smoothing alive. Regroup its result on completion.
            self.params=params
            return
        self.halt()
        self.apply.setEnabled(False)
        self.study = self.grey = None
        self.stats.clear()
        self.pic.setText('Calculating…')
        self.params = params
        self.status.setText('Analysing %d × %d px' % dims(*self.key[1:],edge))
        self.pending.start(180)
        self.display()

    def start(self):
        self.stop,self.messages = Event(),SimpleQueue()
        self.progress.setValue(0)
        self.progress.show()
        self.abort.show()
        self.running=self.params
        worker = Worker(self.source,self.params,self.cache,self.stop,self.messages)
        C.QThreadPool.globalInstance().start(worker)
        self.poll.start(50)

    def collect(self):
        try:
            while self.messages is not None:
                kind,payload = self.messages.get_nowait()
                if kind=='progress':
                    self.progress.setValue(payload)
                    continue
                self.halt()
                if kind=='error':
                    self.status.setText(payload)
                    return
                self.cache,self.study,cuts,self.rows = payload
                if self.running!=self.params:
                    self.schedule()
                    return
                if self.study.isNull():
                    self.status.setText('Insufficient memory for preview.')
                    return
                self.display()
                self.stats.load(cuts,self.rows,self.cache['hist'])
                self.status.setText('%d × %d px · Refresh after painting.' % self.cache['size'])
                self.apply.setEnabled(True)
        except Empty:
            pass

    def display(self,*args):
        if self.source is None:
            return
        width,height = self.pic.width(),self.pic.height()
        if min(width,height)<3:
            return
        images=[]
        if self.views[0].isChecked():
            images.append(self.source)
        if self.study is not None:
            if self.views[1].isChecked():
                if self.grey is None:
                    self.grey=grey_image(self.cache['raw'],*self.cache['size'])
                images.append(self.grey)
            if self.views[2].isChecked():
                images.append(self.study)
        if not images:
            # Drop a deselected Original immediately while analysis is pending.
            self.pic.setText('Calculating…' if self.pending.isActive() or self.stop is not None
                             else 'Click Refresh to calculate.')
            return
        pix = G.QPixmap(width,height)
        pix.fill(G.QColor('#373737'))
        painter = G.QPainter(pix)
        try:
            tall = width/height < self.source.width()/self.source.height()
            sw = width if tall else width//len(images)
            sh = height//len(images) if tall else height
            for i,img in enumerate(images):
                scaled = img.scaled(sw,sh,aspect.KeepAspectRatio,transform.SmoothTransformation)
                painter.drawImage((0 if tall else i*sw)+(sw-scaled.width())//2,
                                  (i*sh if tall else 0)+(sh-scaled.height())//2,scaled)
        finally:
            painter.end()
        self.pic.setPixmap(pix)

    def commit(self,*args):
        doc = Krita.instance().activeDocument()
        if not doc or self.key!=document_id(doc) or self.study is None:
            self.reset()
            self.status.setText('Document changed. Click Refresh.')
            return
        self.apply.setEnabled(False)
        try:
            add_layer(doc,self.study,len(self.rows))
            self.status.setText('Layer verified. Hide studies before refreshing.')
        except Exception as exc:
            self.status.setText(str(exc))
        finally:
            self.apply.setEnabled(self.study is not None)


ACTION = 'adaptive_value_study'
DOCK = 'adaptive_value_study_dock'


def value_icon():
    """Three-value disc. Draw a large transparent master for HiDPI screens."""
    pm = G.QPixmap(96,96)
    pm.fill(G.QColor(0,0,0,0))
    p = G.QPainter(pm)
    p.setRenderHint(getattr(G.QPainter,'RenderHint',G.QPainter).Antialiasing)
    shape = G.QPainterPath()
    shape.addEllipse(C.QRectF(7,7,82,82))
    p.setClipPath(shape)
    for x,width,v in [(0,34,42),(34,28,140),(62,34,244)]:
        p.fillRect(x,0,width,96,G.QColor(v,v,v))
    p.setClipping(False)
    p.setPen(G.QPen(G.QColor('#222222'),6))
    p.drawPath(shape)
    p.setPen(G.QPen(G.QColor('#eeeeee'),3))
    p.drawPath(shape)
    p.end()
    return G.QIcon(pm)


def normalized(s):
    return ''.join(c for c in s.lower() if c.isalnum())


def identifiers(bar,a):
    widget = bar.widgetForAction(a)
    for obj in (a,widget):
        if obj is None:
            continue
        yield normalized(obj.objectName())
        if hasattr(obj,'text'):
            yield normalized(obj.text())
        yield normalized(obj.toolTip())
        if isinstance(obj,W.QToolButton) and obj.defaultAction():
            yield normalized(obj.defaultAction().objectName())


def place_on_brushes(main,action):
    """Krita 5.2 groups several tool buttons into a single QWidgetAction."""
    bar = main.findChild(W.QToolBar,'BrushesAndStuff')
    if bar is None:
        return False
    items = bar.actions()
    before = next((a for a in items if a.objectName()=='expanding_spacer_1'),None)
    group = None
    for a in items:
        if a.objectName()=='mirror_actions':
            group = a
        container = bar.widgetForAction(a)
        if container is None:
            continue
        buttons = container.findChildren(W.QToolButton)
        if isinstance(container,W.QToolButton):
            buttons.append(container)
        if any(b.defaultAction() is not None and
               b.defaultAction().objectName()=='wrap_around_mode' for b in buttons):
            group = a
            break
    if group is not None:
        i = items.index(group)+1
        before = items[i] if i<len(items) else None
    elif before is None:
        return False
    if action in items:
        return True
    for other in main.findChildren(W.QToolBar):
        if action in other.actions():
            if not other.property('valueStudyFallback'):
                return True
            other.removeAction(action)
            other.setProperty('valueStudyFallback',0)
    bar.setProperty('valueStudyAuto',True)
    if before is None:
        bar.addAction(action)
    else:
        bar.insertAction(before,action)
    return action in bar.actions()


def insert_button(main,action):
    top = getattr(C.Qt,'ToolBarArea',C.Qt).TopToolBarArea
    bars = [b for b in main.findChildren(W.QToolBar)
            if b.window()==main and b.isVisible() and main.toolBarArea(b)==top]
    if not bars:
        return
    if action.icon().isNull():
        action.setIcon(value_icon())
    if not action.isVisible():
        action.setVisible(True)
    # Keep manual placements. Reconsider an automatic fallback if Krita
    # finished building the brushes toolbar after our first insertion.
    previous = None
    for b in main.findChildren(W.QToolBar):
        for a in b.actions():
            if a==action or a.objectName()==ACTION:
                if not b.property('valueStudyFallback'):
                    # If the new icon went into Qt's overflow menu on a
                    # narrow screen, put it at the visible start instead.
                    button = b.widgetForAction(a)
                    more = b.findChild(W.QToolButton,'qt_toolbar_ext_button')
                    if (b in bars and b.property('valueStudyAuto') and button is not None
                            and not button.isVisible() and more is not None
                            and more.isVisible() and b.actions()[0]!=a):
                        b.insertAction(b.actions()[0],a)
                    return
                previous = b
    if place_on_brushes(main,action):
        return
    choices = []
    for bar in bars:
        score = 2 if 'brush' in normalized(bar.objectName()+bar.windowTitle()) else 1
        actions = [a for a in bar.actions() if a!=action]
        pos = 0
        for i,a in enumerate(actions):
            names = tuple(identifiers(bar,a))
            if any('wraparound' in name or 'wrapmode' in name for name in names):
                score,pos = 4,i+1
                break
            if any('mirror' in name or 'symmetry' in name for name in names):
                score,pos = 3,i+1
        choices.append((score,bar,actions,pos))
    score,bar,actions,pos = max(choices,key=lambda item:item[0])
    if previous is not None:
        if previous==bar and score<4 and previous.property('valueStudyFallback')==score:
            return
        previous.removeAction(action)
        previous.setProperty('valueStudyFallback',0)
    bar.setProperty('valueStudyAuto',True)
    bar.setProperty('valueStudyFallback',score if score<4 else 0)
    if pos<len(actions):
        bar.insertAction(actions[pos],action)
    else:
        bar.addAction(action)


class ToolbarInstaller(C.QObject):
    """Debounce workspace changes, including toolbar reconstruction after startup."""
    def __init__(self,main,action):
        super().__init__(main)
        self.main,self.action = main,action
        self.delay = C.QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.install)
        main.installEventFilter(self)
        self.delay.start(0)

    def eventFilter(self,obj,event):
        e = C.QEvent.Type
        if event.type() in (e.Show,e.Hide,e.Resize,e.ChildAdded,e.ActionAdded,e.ActionRemoved):
            self.delay.start(80)
        return False

    def install(self):
        try:
            for bar in self.main.findChildren(W.QToolBar):
                bar.installEventFilter(self)
            insert_button(self.main,self.action)
        except RuntimeError:
            # The main window is being torn down.
            return


def default_key(action,sequence):
    # The .action file supplies configurable defaults. Older installations
    # may still have the previous (blank) action metadata after an upgrade.
    if not action.shortcuts() and b'defaultShortcuts' not in action.dynamicPropertyNames():
        action.setShortcut(G.QKeySequence(sequence))
    action.setAutoRepeat(False)


# Keep the repair timer in the Python module, independent of temporary Window
# wrappers or the main window supplied during createActions.
_installers = {}
_watch = None

def ensure_installer(main,action):
    key = id(main)
    current = _installers.get(key)
    if current is not None:
        try:
            if current.parent()==main and current.action==action:
                return current
        except RuntimeError:
            pass
    installer = ToolbarInstaller(main,action)
    installer.setObjectName('value_study_installer_132')
    _installers[key] = installer
    main.destroyed.connect(lambda *args: _installers.pop(key,None))
    return installer


def check_active_toolbar():
    try:
        app = Krita.instance()
        win = app.activeWindow()
        if not win:
            return
        main = win.qwindow()
        if main is None or not main.isVisible():
            return
        bar = main.findChild(W.QToolBar,'BrushesAndStuff')
        if bar is not None and any(a.objectName()==ACTION for a in bar.actions()):
            return
        action = app.action(ACTION) if hasattr(app,'action') else None
        if action is None:
            return
        installer = ensure_installer(main,action)
        installer.install()
    except RuntimeError:
        # Windows can be destroyed while the app is quitting.
        return


def start_toolbar_watch():
    global _watch
    if _watch is None and W.QApplication.instance() is not None:
        _watch = C.QTimer()
        _watch.timeout.connect(check_active_toolbar)
        _watch.start(1800)


_previews = {}

def preview_for(main):
    from .preview import Preview
    key=id(main)
    if key not in _previews:
        _previews[key]=Preview(main,Worker,StudyDock)
        main.destroyed.connect(lambda *args:_previews.pop(key,None))
    return _previews[key]


def launch_preview(action,mode):
    win=Krita.instance().activeWindow()
    if win and win.qwindow() is not None:
        preview=preview_for(win.qwindow())
        preview.actions[mode]=action
        preview.trigger(action,mode)


class StudyMenu(Extension):
    def setup(self):
        pass

    def createActions(self,window):
        start_toolbar_watch()
        main = window.qwindow()
        preview = preview_for(main) if main is not None else None
        if preview is not None:
            main._value_study_preview = preview
        shortcut = window.createAction(ACTION+'_toggle','Toggle Value Study Preview','tools/scripts')
        default_key(shortcut,'Ctrl+Alt+V')
        if preview is not None:
            preview.actions['toggle']=shortcut
        shortcut.triggered.connect(lambda checked=False,a=shortcut:launch_preview(a,'toggle'))
        action = window.createAction(ACTION,'Toggle Value Study Panel','tools/scripts')
        action.setIcon(value_icon())
        action.setIconText('Value Study')
        action.setToolTip('Show or hide Value Study')
        action.triggered.connect(self.toggle)
        default_key(action,'Ctrl+Alt+Shift+V')
        if main is not None:
            ensure_installer(main,action)

    def toggle(self,*args):
        win = Krita.instance().activeWindow()
        if not win:
            return
        main = win.qwindow()
        dock = main.findChild(W.QDockWidget,DOCK)
        if dock is None:
            dock = next((d for d in main.findChildren(W.QDockWidget)
                         if isinstance(d,StudyDock)),None)
        if dock is None:
            return
        # A tabbed dock can be visible to Qt but obscured by a sibling tab.
        if dock.isVisible() and not dock.visibleRegion().isEmpty():
            dock.hide()
            return
        dock.show()
        dock.raise_()
        if isinstance(dock,StudyDock):
            dock.capture()
