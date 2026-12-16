"""Replay real detections (VolleyVision model output from Chris's PC, test-data branch) through the tracker.
Get the data: git clone -b test-data <repo> testdata ; export VB_TESTDATA=testdata/data
clip1-4 at 960 px came from older files not in the repo; use VBRES=1280 (default for others).
Run: VBRES=1280 python replay_real.py clip14 clip6"""
import os as _os
COMPANION = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", ".."))
import gzip, json, sys
DATA = _os.environ.get('VB_TESTDATA', 'testdata/data')  # test-data branch checkout: data/clipN
sys.path.insert(0, COMPANION)
from vbtracer.tracker import Candidate, Tracker, TrackerConfig

NET_FIX = {'clip3': [[0.15, 0.352], [0.89, 0.348]], 'clip4': [[0.19, 0.392], [0.89, 0.403]]}
NET_EYE = {'clip1': [[0.15, 0.388], [0.89, 0.395]], 'clip2': [[0.125, 0.36], [0.86, 0.383]],
           'clip3': [[0.15, 0.36], [0.88, 0.375]], 'clip4': [[0.19, 0.395], [0.89, 0.41]], 'clip5': [[0.22, 0.43], [0.78, 0.445]]}
import os
RES = os.environ.get('VBRES', '960')
_cache = {}
def load(clip):
    key = (clip, RES)
    if key in _cache:
        return _cache[key]
    if RES == '1280' or clip not in ('clip1', 'clip2', 'clip3', 'clip4'):
        d = json.load(gzip.open(f'{DATA}/{clip}/dets_1280.json.gz'))
        net = None
        notes = open(f'{DATA}/{clip}/NOTES.md').read()
        import re
        m = re.search(r'\*\*By eye \(correct\):\*\*\s*([0-9.]+),\s*([0-9.]+),\s*([0-9.]+),\s*([0-9.]+)', notes)
        if m:
            v = list(map(float, m.groups()))
            net = [[v[0], v[1]], [v[2], v[3]]]
        d['header']['net'] = net or NET_EYE.get(clip)
    else:
        base = _os.environ.get('VB_OLD960', 'old960')  # clip1-4 960 px files (not in the repo)
        d = json.load(gzip.open(f'{base}/{clip}_dets.json.gz'))
        if clip in NET_FIX:
            d['header']['net'] = NET_FIX[clip]
    _cache[key] = d
    return d

def replay(clip, cfg_over=None, tracker_cls=Tracker):
    d = load(clip)
    h = d['header']
    cfg = TrackerConfig(aspect=h['width'] / h['height'], start_score=h.get('start_score', 0.25))
    for k, v in (cfg_over or {}).items():
        setattr(cfg, k, v)
    tr = tracker_cls(cfg, net=tuple(map(tuple, h['net'])))
    ev = []
    for t, cands in d['rows']:
        cs = [Candidate(x, y, s, size=sz) for x, y, sz, s in cands]
        ev += tr.update(t, cs)
    return tr, ev

def summary(ev):
    from collections import Counter
    dropped = {e['seg'] for e in ev if e['type'] == 'drop'}
    ev = [e for e in ev if e.get('seg') not in dropped]
    shown = [e for e in ev if e['type'] == 'segment_start' and abs(e['t'] - e['flight']) < 2e-3]
    lab = Counter()
    labels = {}
    for e in ev:
        if e['type'] == 'segment_start' and abs(e['t'] - e['flight']) < 2e-3: labels[e['seg']] = e['label']
        if e['type'] == 'label' and e['seg'] in labels: labels[e['seg']] = e['label']
    lab = Counter(labels.values())
    ends = Counter(e['reason'] for e in ev if e['type'] == 'segment_end')
    return dict(flights=len(shown), labels=dict(lab), crossings=sum(e['type'] == 'net_cross' for e in ev),
                rally_ends=[round(e['t'], 1) for e in ev if e['type'] == 'rally_end'], ends=dict(ends))

if __name__ == '__main__':
    for clip in sys.argv[1:] or ['clip14']:
        tr, ev = replay(clip)
        print(clip, summary(ev))
