import { useEffect, useMemo, useState } from 'react';
import { api } from '../../api';
import { useWidth } from '../../hooks';
import { fmt, tsShort } from '../../format';
import { Callout, ErrorBox, Flags, Skeleton, Table } from '../../components';

const PRESETS = [
  { name: 'Panaji', lat: 15.4909, lon: 73.8278 },
  { name: 'Mumbai', lat: 19.076, lon: 72.8777 },
  { name: 'Gangtok', lat: 27.3389, lon: 88.6065 },
  { name: 'Agartala', lat: 23.8315, lon: 91.2868 },
  { name: 'Ratnagiri', lat: 16.99, lon: 73.31 },
];
const HOURS = Array.from({ length: 24 }, (_, i) => String(i).padStart(2, '0'));

function buildPaths(geo, proj) {
  const ring = (r) => `M${r.map((c) => { const p = proj(c[0], c[1]); return `${p[0].toFixed(1)} ${p[1].toFixed(1)}`; }).join('L')}Z`;
  const geom = (g) => (g.type === 'Polygon' ? [g.coordinates] : g.coordinates).map((poly) => poly.map(ring).join('')).join('');
  return geo.features.map((f) => {
    const b = [Infinity, Infinity, -Infinity, -Infinity];
    const w2 = (c) => {
      if (typeof c[0] === 'number') {
        b[0] = Math.min(b[0], c[0]); b[1] = Math.min(b[1], c[1]);
        b[2] = Math.max(b[2], c[0]); b[3] = Math.max(b[3], c[1]);
      } else c.forEach(w2);
    };
    w2(f.geometry.coordinates);
    return {
      id: f.properties.region_id, name: f.properties.name, level: f.properties.level, state: f.properties.state,
      d: geom(f.geometry), lon: (b[0] + b[2]) / 2, lat: (b[1] + b[3]) / 2,
    };
  });
}

export default function MapPoint({ meta }) {
  const [metric, setMetric] = useState('temperature_2m_mean');
  const [date, setDate] = useState('2026-12-10');
  const [asOfSel, setAsOfSel] = useState('');
  const [custom, setCustom] = useState(`${meta.dates.lo}T06:00`);
  const [mv, setMv] = useState(null);
  const [mapErr, setMapErr] = useState(null);
  const [geo, setGeo] = useState(null);
  const [geoErr, setGeoErr] = useState(null);
  const [selected, setSelected] = useState(null);
  const [marker, setMarker] = useState(null);

  const [lat, setLat] = useState('15.4909');
  const [lon, setLon] = useState('73.8278');
  const [variable, setVariable] = useState('temperature_2m');
  const [pdate, setPdate] = useState('2026-12-10');
  const [hour, setHour] = useState('06');
  const [kind, setKind] = useState('actual');
  const [run, setRun] = useState('');
  const [pt, setPt] = useState(null);
  const [ptErr, setPtErr] = useState(null);
  const [ptBusy, setPtBusy] = useState(false);

  const asOf = asOfSel === '' ? '' : asOfSel === '__custom' ? (custom.length === 16 ? `${custom}:00` : custom) : asOfSel;

  const [boxRef, boxW] = useWidth();
  const W = Math.max(300, Math.round(boxW || 640));
  const H = Math.round(Math.min(620, Math.max(360, W * 0.82)));

  const proj = useMemo(() => {
    if (!geo) return null;
    let x0 = Infinity; let y0 = Infinity; let x1 = -Infinity; let y1 = -Infinity;
    const walk = (c) => {
      if (typeof c[0] === 'number') {
        x0 = Math.min(x0, c[0]); x1 = Math.max(x1, c[0]);
        y0 = Math.min(y0, c[1]); y1 = Math.max(y1, c[1]);
      } else c.forEach(walk);
    };
    geo.features.forEach((f) => walk(f.geometry.coordinates));
    const pad = 14;
    const sc = Math.min((W - pad * 2) / (x1 - x0), (H - pad * 2) / (y1 - y0));
    const ox = (W - (x1 - x0) * sc) / 2;
    const oy = (H - (y1 - y0) * sc) / 2;
    return (plon, plat) => [ox + (plon - x0) * sc, oy + (y1 - plat) * sc];
  }, [geo, W, H]);
  const paths = useMemo(() => (geo && proj ? buildPaths(geo, proj) : []), [geo, proj]);

  useEffect(() => {
    api('/api/weather/regions.geojson').then(setGeo, (e) => setGeoErr(e));
  }, []);

  useEffect(() => {
    let alive = true;
    setMapErr(null);
    const p = { metric, date };
    if (asOf) p.as_of = asOf;
    api('/api/weather/map_values', p).then(
      (d) => { if (alive) setMv(d); },
      (e) => { if (alive) setMapErr(e); },
    );
    return () => { alive = false; };
  }, [metric, date, asOf]);

  const valBy = new Map((mv?.values || []).map((v) => [v.region_id, v]));
  const nums = (mv?.values || []).map((v) => v.value).filter((v) => v != null);
  const lo = nums.length ? Math.min(...nums) : 0;
  const hi = nums.length ? Math.max(...nums) : 1;
  const unit = mv?.info?.unit || '';
  const opacity = (v) => (v.value == null ? 0.06 : 0.14 + 0.8 * ((v.value - lo) / (hi - lo || 1)));
  const selReg = selected ? meta.regions.find((r) => r.region_id === selected) : null;
  const selVal = selected ? valBy.get(selected) : null;

  const selectRegion = (p) => {
    setSelected(p.id);
    setLat(p.lat.toFixed(3));
    setLon(p.lon.toFixed(3));
  };

  const openInExplorer = (id) => {
    try { window.sessionStorage.setItem('gs-explore-region', id); } catch (e) { /* ignore */ }
    window.location.hash = '#/weather/explore';
  };

  const runPoint = async (e) => {
    if (e) e.preventDefault();
    setPtBusy(true);
    setPtErr(null);
    setPt(null);
    const p = { lat: Number(lat), lon: Number(lon), variable, valid_ts: `${pdate}T${hour}:00`, kind };
    if (kind === 'forecast' && run) p.issue_ts = run;
    try {
      const d = await api('/api/weather/point', p);
      setPt(d);
      setMarker({ lon: Number(lon), lat: Number(lat) });
    } catch (err) {
      setPtErr(err.message);
    } finally {
      setPtBusy(false);
    }
  };

  return (
    <div className="view">
      <div className="card">
        <div className="toolbar" style={{ marginBottom: 0 }}>
          <div className="field">
            <label htmlFor="mp-metric">Metric</label>
            <select id="mp-metric" value={metric} onChange={(e) => setMetric(e.target.value)}>
              {meta.metrics.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
            </select>
          </div>
          <div className="field">
            <label htmlFor="mp-date">Date</label>
            <input id="mp-date" type="date" value={date} min={meta.dates.data_lo} max={meta.dates.data_hi} onChange={(e) => setDate(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="mp-asof">As-of replay</label>
            <select id="mp-asof" value={asOfSel} onChange={(e) => setAsOfSel(e.target.value)}>
              <option value="">Current (latest known)</option>
              {meta.as_of_presets.map((p) => <option key={p.key} value={p.value}>{p.label}</option>)}
              <option value="__custom">Custom UTC time…</option>
            </select>
          </div>
          {asOfSel === '__custom' && (
            <div className="field">
              <label htmlFor="mp-custom">Custom UTC time</label>
              <input id="mp-custom" type="datetime-local" value={custom} onChange={(e) => setCustom(e.target.value)} />
            </div>
          )}
        </div>
        <div className="mt">
          <Callout>Click a region to inspect its value and drop its centre into the point query. The map is drawn from the bundled geoBoundaries polygons (ADM1 CC BY 2.5 IN, ADM2 ODbL 1.0) with the same area weights the pipeline uses.</Callout>
        </div>
      </div>

      <div className="map-layout gap-top">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>District &amp; state values</h3>
              <p className="card-sub">
                {mv ? `${mv.info.label} · ${mv.date}${asOf ? ` · as of ${asOf}` : ''} · ${nums.length} regions with values` : 'Loading…'}
              </p>
            </div>
          </div>
          {geoErr && <ErrorBox error={geoErr} />}
          {mapErr && <ErrorBox error={mapErr} />}
          <div className="map-box" ref={boxRef}>
            {!geo && <div className="chart-empty" style={{ margin: 14 }}>Loading region geometry…</div>}
            {geo && proj && (
              <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Choropleth map of regions">
                {paths.map((p) => {
                  const v = valBy.get(p.id);
                  const has = v && v.value != null;
                  return (
                    <path
                      key={p.id}
                      className={`reg ${selected === p.id ? 'sel' : ''}`}
                      d={p.d}
                      fill={has ? 'var(--b)' : 'var(--surface-2)'}
                      fillOpacity={has ? opacity(v).toFixed(2) : 0.25}
                      onClick={() => selectRegion(p)}
                    >
                      <title>{`${p.name}${p.level === 'district' ? ` (${p.state})` : ''}: ${has ? `${fmt(v.value, 2)} ${unit}` : 'no value'}${v && v.flag && v.flag !== 'OK' ? ` · ${v.flag}` : ''}`}</title>
                    </path>
                  );
                })}
                {marker && proj && (() => {
                  const m = proj(marker.lon, marker.lat);
                  return <circle cx={m[0].toFixed(1)} cy={m[1].toFixed(1)} r="4.5" fill="var(--c)" stroke="var(--bg)" strokeWidth="1.5"><title>Queried point</title></circle>;
                })()}
              </svg>
            )}
          </div>
          <div className="map-legend">
            <span>{fmt(lo, 1)} {unit}</span>
            <div className="bar" />
            <span>{fmt(hi, 1)} {unit}</span>
          </div>
          {selReg && (
            <div className="mt">
              <div className="section-label">Selected region</div>
              <div className="row-item">
                <b>{selReg.name}</b>
                <span className="chip">{selReg.level}{selReg.level === 'district' ? ` · ${selReg.state}` : ''}</span>
                {selVal && selVal.value != null && <span className="chip"><b>{fmt(selVal.value, 2)} {unit}</b></span>}
                {selVal && <Flags value={selVal.flag} />}
                <span className="grow small muted">{selVal ? `${selVal.product} · known ${tsShort(selVal.known_ts)}` : 'no value for this metric and date'}</span>
                <button className="btn sm" type="button" onClick={() => openInExplorer(selReg.region_id)}>Open in Explorer →</button>
              </div>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-head">
            <div>
              <h3>Point query</h3>
              <p className="card-sub">Bilinear interpolation on the four surrounding 0.25° nodes. Ask for any place in the box, not only a district.</p>
            </div>
          </div>
          <div className="preset-row mb">
            {PRESETS.map((p) => (
              <button key={p.name} type="button" onClick={() => { setLat(String(p.lat)); setLon(String(p.lon)); }}>{p.name}</button>
            ))}
          </div>
          <form onSubmit={runPoint}>
            <div className="toolbar">
              <div className="field">
                <label htmlFor="pt-lat">Latitude</label>
                <input id="pt-lat" type="number" step="0.01" value={lat} onChange={(e) => setLat(e.target.value)} style={{ width: 96 }} />
              </div>
              <div className="field">
                <label htmlFor="pt-lon">Longitude</label>
                <input id="pt-lon" type="number" step="0.01" value={lon} onChange={(e) => setLon(e.target.value)} style={{ width: 96 }} />
              </div>
              <div className="field">
                <label htmlFor="pt-var">Variable</label>
                <select id="pt-var" value={variable} onChange={(e) => setVariable(e.target.value)}>
                  {Object.entries(meta.variables).map(([k, v]) => <option key={k} value={k}>{v.label} ({v.unit})</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="pt-date">Date (UTC)</label>
                <input id="pt-date" type="date" value={pdate} min={meta.dates.data_lo} max={meta.dates.data_hi} onChange={(e) => setPdate(e.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="pt-hour">Hour UTC</label>
                <select id="pt-hour" value={hour} onChange={(e) => setHour(e.target.value)}>
                  {HOURS.map((h) => <option key={h} value={h}>{h}:00</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="pt-kind">Source</label>
                <select id="pt-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
                  <option value="actual">Reanalysis (ERA5)</option>
                  <option value="forecast">Forecast (IFS run)</option>
                </select>
              </div>
              {kind === 'forecast' && (
                <div className="field">
                  <label htmlFor="pt-run">Run</label>
                  <select id="pt-run" value={run} onChange={(e) => setRun(e.target.value)}>
                    <option value="">Latest available</option>
                    {meta.runs.map((r) => <option key={r.issue_ts} value={r.issue_ts}>{tsShort(r.issue_ts)}Z</option>)}
                  </select>
                </div>
              )}
              <button className="btn primary" type="submit" disabled={ptBusy} style={{ alignSelf: 'flex-end' }}>
                {ptBusy ? <><span className="spin" /> Querying…</> : 'Query point →'}
              </button>
            </div>
          </form>

          <div className="point-result">
            {ptErr && <Callout tone="warn">{ptErr}</Callout>}
            {pt && (
              <>
                <div className="point-big">{fmt(pt.value, 2)} <small>{pt.unit} · {pt.variable_label}</small></div>
                <div className="small muted">
                  {pt.valid_ts} UTC · {pt.region_name ? `${pt.region_name} (${pt.region})` : 'inside the loaded grid, outside the mapped regions'} ·{' '}
                  {pt.kind === 'forecast' ? `forecast run ${tsShort(pt.issue_ts)}Z` : (pt.nodes[0]?.product || 'ERA5')}
                </div>
                <div className="mt">
                  <Table
                    cols={[
                      { label: 'Node (lat, lon)', render: (r) => <span className="mono small">{r.node[0]}, {r.node[1]}</span> },
                      { label: 'Weight', k: 'weight', cls: 'num', fmt: (v) => fmt(v, 3) },
                      { label: 'Product', k: 'product' },
                      { label: 'Known (UTC)', k: 'known_ts', fmt: (v) => tsShort(v) },
                    ]}
                    rows={pt.nodes}
                  />
                </div>
                <div className="mt"><Callout>{pt.method} {pt.note}</Callout></div>
              </>
            )}
            {!pt && !ptErr && !ptBusy && (
              <Callout>Pick a city above or click a region on the map, then press <b>Query point</b>. Points outside the loaded grid return an error instead of an extrapolated value.</Callout>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
