"""Trinity release-only data split. Keep canonical research inputs intact."""
import base64, hashlib, json, os, shutil, sys, tempfile
from pathlib import Path

LOADER = """
  const initialRS = {snapshots:data.snapshots, rsi_charts:data.rsi_charts};
  let rsPart = 0, rsSequence = 0;
  function renderDate(dateId) {
    const seq = ++rsSequence, part = data.parts[dateId];
    const show = payload => {
      if (seq !== rsSequence) return;
      if (!payload.snapshots[dateId]) throw Error('Missing date');
      data.snapshots = payload.snapshots;
      data.rsi_charts = payload.rsi_charts;
      rsPart = part;
      renderLoadedDate(dateId);
    };
    if (part === rsPart) return show(data);
    if (part === 0) return show(initialRS);
    const box = document.createElement('dialog');
    box.textContent = 'Loading history for ' + dateId + '…';
    box.oncancel = e => e.preventDefault();
    document.body.append(box);
    box.showModal();
    const ctrl = new AbortController();
    const timeout = setTimeout(()=>ctrl.abort(), 30000);
    fetch(data.folder + '/' + part + '.js', {signal:ctrl.signal})
      .then(r => {if (!r.ok) throw Error(r.status); return r.json();})
      .then(show)
      .catch(() => {
        if (seq !== rsSequence) return;
        dateSelect.selectedIndex = 0;
        renderDate(dateSelect.value);
        alert('History unavailable. Returned to latest. Reload the dashboard and retry.');
      })
      .finally(()=>{clearTimeout(timeout);box.remove();});
  }
  function renderLoadedDate(dateId) {"""

def pack(stage, source=None):
    page = stage/'rs_leadership.html'
    html = page.read_text(encoding='utf-8-sig')
    tag = '<script src="rs_leadership_data.js"></script>'
    marker = '  function renderDate(dateId) {'
    if html.count(tag)!=1 or html.count(marker)!=1:
        raise ValueError('Unexpected dashboard layout')
    raw = (source or stage/'rs_leadership_data.js').read_bytes()
    obj = json.loads(raw.split(b'=',1)[1].strip().rstrip(b';'))
    folder = 'rs-'+hashlib.sha256(raw).hexdigest()[:20]
    dest = stage/folder
    dest.mkdir(mode=0o755)
    dest.chmod(0o755)
    snapshots = obj.pop('snapshots')
    rsi = obj.pop('rsi_charts')
    obj.pop('ema20_history',None)  # retained in canonical file
    days = sorted(snapshots,reverse=True)
    daily = sorted(x[0] for x in obj['daily_dates'])
    if set(days)!=set(daily+[x[0] for x in obj['weekly_dates']]) or rsi['version']!=1:
        raise ValueError('Date or RSI format mismatch')
    dates = rsi['dates']
    pos = {d:i for i,d in enumerate(dates)}
    series = {k:base64.b64decode(v,validate=True) for k,v in rsi['series'].items()}
    if any(len(v)!=4*len(dates) for v in series.values()):
        raise ValueError('RSI alignment')
    if any(obj[k][-1][0] not in days[:30] for k in ('daily_dates','weekly_dates')):
        raise ValueError('Latest date outside initial block')
    obj.update(folder=folder,parts={d:i//30 for i,d in enumerate(days)})
    for i in range(0,len(days),30):
        batch = days[i:i+30]
        required = set(batch)
        for d in batch:
            required.update([x for x in daily if x<=d][-4:])
        lo = max(0,pos[batch[-1]]-max(210,rsi['bars']))
        hi = pos[batch[0]]+1
        chart = dict(rsi,dates=dates[lo:hi],series={
            k:base64.b64encode(v[4*lo:4*hi]).decode() for k,v in series.items()})
        payload = dict(snapshots={d:snapshots[d] for d in sorted(required)},rsi_charts=chart)
        if i==0:
            payload.update(obj)
        content = json.dumps(payload,separators=(',',':'),allow_nan=False)
        check = json.loads(content)
        if check['snapshots']!=payload['snapshots'] or any(
            base64.b64decode(check['rsi_charts']['series'][k])!=v[4*lo:4*hi] for k,v in series.items()):
            raise ValueError('Replay parity failed')
        out = dest/f'{i//30}.js'
        out.write_text(content if i else 'window.RS_DATA = '+content+';')
        out.chmod(0o644)
    page.write_text(html.replace(tag,f'<script src="{folder}/0.js"></script>').replace(marker,LOADER))
    print('Verified dates',len(days),'initial MiB',round((dest/'0.js').stat().st_size/1048576,3))
    return folder

