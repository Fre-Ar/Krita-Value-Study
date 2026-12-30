"""Analysis uses owned images and buffers. Never access a Krita document from a worker."""
from collections import Counter
from . import engine
try:
    from PyQt5 import QtCore as C, QtGui as G, QtWidgets as W
    fmt, transform, aspect, align = (G.QImage, C.Qt, C.Qt, C.Qt)
except ImportError:
    from PyQt6 import QtCore as C, QtGui as G, QtWidgets as W
    fmt, transform, aspect, align = (G.QImage.Format, C.Qt.TransformationMode,
                                     C.Qt.AspectRatioMode, C.Qt.AlignmentFlag)


def grey_image(raw, w, h):
    return G.QImage(raw, w, h, w, fmt.Format_Grayscale8).copy()


def dims(w,h,edge):
    edge = max(1,min(max(w,h),edge))
    return (max(1,round(w*edge/max(w,h))), max(1,round(h*edge/max(w,h))))


def compute(image, params, cache, report):
    edge, mode, k, fixed = params
    w,h = dims(image.width(),image.height(),edge)
    if cache.get('size') != (w,h):
        report(0)
        reduced = image.scaled(w,h,aspect.IgnoreAspectRatio,transform.SmoothTransformation)
        if reduced.isNull():
            raise MemoryError('Unable to resize the source.')
        raw = bytearray()
        for y in range(0,h,64):
            report(20*y/h)
            rows = min(h-y,64)
            tile = reduced.copy(0,y,w,rows).convertToFormat(fmt.Format_RGBA8888)
            if tile.isNull():
                raise MemoryError('Unable to read image pixels.')
            raw.extend(engine.luma(tile.constBits().asstring(w*rows*4)))
        cache = dict(size=(w,h), raw=bytes(raw))
        del raw,reduced
    if cache.get('mode') != mode:
        report(20)
        values = engine.smooth(cache['raw'],w,h,mode,lambda f: report(20+73*f))
        report(94)
        cache = dict(size=(w,h),raw=cache['raw'],mode=mode,values=values,hist=Counter(values))
    report(98)
    result,cuts,rows = engine.group(cache['values'],k,fixed,cache['hist'])
    return cache, grey_image(result,w,h), cuts, rows


def add_layer(doc, study, group_count):
    w,h = doc.width(),doc.height()
    node = doc.createNode('Value Study · %d groups · %d px' %
                          (group_count,max(study.width(),study.height())), 'paintlayer')
    if not node or node.colorModel()!='RGBA' or node.colorDepth()!='U8':
        raise ValueError('Use an 8-bit RGB/Alpha document for layer output.')
    root = doc.rootNode()
    full = study.scaled(w,h,aspect.IgnoreAspectRatio,transform.FastTransformation)
    if full.isNull():
        raise MemoryError('Unable to allocate the study layer.')
    if root.addChildNode(node,None) is False:
        raise RuntimeError('Could not insert a study layer.')
    try:
        doc.waitForDone()
        for y in range(0,h,128):
            rows = min(h-y,128)
            tile = full.copy(0,y,w,rows).convertToFormat(fmt.Format_RGBA8888)
            if tile.isNull():
                raise MemoryError('Unable to allocate an output strip.')
            # Opaque neutral greys have identical RGBA and BGRA bytes.
            data = tile.constBits().asstring(w*rows*4)
            # Some Krita SIP bindings return None even on success.
            result = node.setPixelData(C.QByteArray(data),0,y,w,rows)
            if bytes(node.pixelData(0,y,w,rows)) != data:
                doc.waitForDone()
                if bytes(node.pixelData(0,y,w,rows)) != data:
                    raise RuntimeError('Read-back failed on row %d (setPixelData returned %r).' %
                                       (y+1,result))
        doc.refreshProjection()
    except Exception:
        root.removeChildNode(node)
        doc.refreshProjection()
        raise
    return node
