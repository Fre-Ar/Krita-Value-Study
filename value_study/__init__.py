from krita import Krita, DockWidgetFactory, DockWidgetFactoryBase
from .plugin import StudyDock, StudyMenu, start_toolbar_watch

app = Krita.instance()
app.addDockWidgetFactory(DockWidgetFactory('adaptive_value_study_dock',
                                           DockWidgetFactoryBase.DockRight if hasattr(DockWidgetFactoryBase,'DockRight') else DockWidgetFactoryBase.DockPosition.DockRight, StudyDock))
menu = StudyMenu(app)
app.addExtension(menu)
start_toolbar_watch()
