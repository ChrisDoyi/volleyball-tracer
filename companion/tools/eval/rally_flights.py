"""List every flight per rally on a real clip (label, length, sightings, how it ended): for checking touch counts.
Run: VBRES=1280 VB_TESTDATA=testdata/data python rally_flights.py clip14"""
import os as _os
COMPANION = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", ".."))
import sys, json
sys.path.insert(0, _os.path.dirname(__file__))
from replay_real import replay
for clip in sys.argv[1:]:
    tr, ev = replay(clip)
    dropped = {e['seg'] for e in ev if e['type'] == 'drop'}
    segs = {}
    for e in ev:
        if e['type'] == 'segment_start':
            segs[e['seg']] = dict(t=e['t'], flight=e.get('flight', e['t']), label=e['label'], n=0, end=None, reason=None, ys=[], sizes=[])
        elif e['type'] == 'point' and e['seg'] in segs:
            segs[e['seg']]['n'] += 1; segs[e['seg']]['ys'].append(e['y'])
        elif e['type'] == 'segment_end' and e['seg'] in segs:
            segs[e['seg']]['end'] = e['t']; segs[e['seg']]['reason'] = e['reason']
        elif e['type'] == 'label' and e['seg'] in segs:
            segs[e['seg']]['label'] = e['label']
    flights = {}
    for sid, s in segs.items():
        if sid in dropped: continue
        f = flights.setdefault(round(s['flight'], 3), dict(label=s['label'], n=0, end=None, reasons=[], ymin=9, ymax=-9))
        f['n'] += s['n']; f['reasons'].append(s['reason'])
        if s['end']: f['end'] = max(f['end'] or 0, s['end'])
        if s['ys']: f['ymin'] = min(f['ymin'], min(s['ys'])); f['ymax'] = max(f['ymax'], max(s['ys']))
        f['label'] = s['label']
    ends = [e['t'] for e in ev if e['type'] == 'rally_end']
    print('==', clip, 'net', tr.net_raw)
    for t in sorted(flights):
        f = flights[t]
        mark = ' <END' if any(0 <= e - (f['end'] or t) < 3 for e in ends) else ''
        print(f"  {t:7.2f} {f['label']:8s} dur {((f['end'] or t)-t):5.2f} n {f['n']:3d} y {f['ymin']:.2f}-{f['ymax']:.2f} {','.join(r or '-' for r in f['reasons'])}{mark}")
