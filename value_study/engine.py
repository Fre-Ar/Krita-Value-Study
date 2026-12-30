"""Value quantization on packed 8-bit greys. No Qt or Krita dependencies."""
from bisect import bisect_right
from math import exp
from collections import Counter


def luma(rgba):
    """BT.709 weights on encoded display RGB. Composite transparency over white."""
    return bytes((((54*r + 183*g + 19*b + 128) >> 8)*a +
                  255*(255-a) + 127)//255 for r,g,b,a in zip(
                      rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4]))


def smooth(data, w, h, kind, progress=None):
    """Two passes of a separable 5-tap filter. Approximate bilateral in mode 1."""
    if not kind:
        return data
    # Similar greys mix, but a large jump decays quickly at sigma = 13/255.
    lut = [round(256*exp(-0.5*(i/13)**2)) if kind == 1 else 256
           for i in range(-255, 256)]
    for repeat in range(2):
        for stride, size, lines, step in ((1,w,h,w),(w,h,w,1)):
            out = bytearray(data)
            if size < 5:
                continue
            for line in range(lines):
                if progress and line % 16 == 0:
                    progress((2*repeat + (step==1) + line/lines)/4)
                start = line*step
                for i in range(start+2*stride, start+(size-2)*stride, stride):
                    a,b,c,d,e = (data[i-2*stride], data[i-stride], data[i],
                                 data[i+stride], data[i+2*stride])
                    x,y,z,t = (lut[a-c+255], 4*lut[b-c+255],
                               4*lut[d-c+255], lut[e-c+255])
                    total = x+y+1536+z+t
                    out[i] = (x*a+y*b+1536*c+z*d+t*e+total//2)//total
            data = out
    return bytes(data)


def optimal_cuts(hist, k):
    """Exact weighted 1D k-means / Multi-Otsu. Return first grey of each new group."""
    levels = sorted(hist)
    m = len(levels)
    # Prefix sums on occupied bins only. Intervals are half-open.
    n, s = [0], [0]
    for v in levels:
        n.append(n[-1]+hist[v])
        s.append(s[-1]+v*hist[v])
    # Maximize sum of squared sums / counts. Total squared pixel values
    # are constant, so this minimizes the within-group squared error.
    prev = [0.0]+[float('-inf')]*m
    splits = []
    for g in range(1, min(k,m)+1):
        curr = [float('-inf')]*(m+1)
        row = [0]*(m+1)
        for end in range(g,m+1):
            for j in range(g-1, end if g > 1 else 1):
                score = prev[j]+(s[end]-s[j])**2/(n[end]-n[j])
                if score > curr[end]:
                    curr[end], row[end] = score, j
        splits.append(row)
        prev = curr
    cuts = []
    end = m
    for row in reversed(splits[1:]):
        start = row[end]
        cuts.append((levels[start-1]+levels[start]+1)//2)
        end = start
    return cuts[::-1]


def group(data, k, fixed=False, hist=None):
    """Return display bytes, input boundaries and (mean, area in %) rows."""
    if hist is None:
        hist = Counter(data)
    cuts = optimal_cuts(hist, k)
    ids = bytes(bisect_right(cuts, v) for v in range(256))
    rows = []
    for i in range(len(cuts)+1):
        count = sum(hist[v] for v in hist if ids[v] == i)
        mean = sum(hist[v]*v for v in hist if ids[v] == i)/count
        rows.append((mean, 100*count/len(data)))
    palette = [round(mean) for mean, _ in rows]
    if fixed and len(rows)>1:
        palette = ([44,125,236] if len(rows)==3 else
                   [round(44+192*i/(len(rows)-1)) for i in range(len(rows))])
    return data.translate(bytes(palette[i] for i in ids)), cuts, rows
