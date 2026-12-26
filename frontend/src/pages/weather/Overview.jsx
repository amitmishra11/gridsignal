import { useEffect, useMemo, useRef, useState } from 'react';
import { api, fetchCached } from '../../api';
import { useLoad, useWidth } from '../../hooks';
import { fmt, niceTicks } from '../../format';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const pad2 = (n) => String(n).padStart(2, '0');
const isNum = (v) => v != null && isFinite(v);

const dayLabel = (iso) => (!iso ? '—' : `${iso.slice(8, 10)} ${MONTHS[+iso.slice(5, 7) - 1]}`);
const monthLabel = (iso) => (!iso ? '' : `${MONTHS[+iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}`);
const runLabel = (ts) => (!ts ? '—' : `${ts.slice(8, 10)} ${MONTHS[+ts.slice(5, 7) - 1]} ${ts.slice(11, 16)}Z`);

function listDates(lo, hi) {
  const out = [];
  const d = new Date(`${lo}T00:00:00Z`);
  const end = new Date(`${hi}T00:00:00Z`);
  while (d <= end && out.length < 40) {
    out.push(d.toISOString().slice(0, 10));
    d.setUTCDate(d.getUTCDate() + 1);
  }
  return out;
}

function shiftDayTime(iso, delta) {
  if (!iso) return '';
  const d = new Date(`${iso}Z`);
  d.setUTCDate(d.getUTCDate() + delta);
  return d.toISOString().slice(0, 19);
}

function minusSecond(iso) {
  const d = new Date(`${iso}Z`);
  d.setUTCSeconds(d.getUTCSeconds() - 1);
  return d.toISOString().slice(0, 19);
}

const VARS = {
  temperature: {
    label: 'Temperature', metricVar: 'temperature_2m', hourly: 'temperature_2m',
    hourUnit: '°C', dailyUnit: '°C', axis: 'Temperature (°C)',
    aggs: [['mean', 'Daily mean', 'temperature_2m_mean'], ['min', 'Daily min', 'temperature_2m_min'], ['max', 'Daily max', 'temperature_2m_max']],
  },
  wind: {
    label: 'Wind', metricVar: 'wind_speed_10m', hourly: 'wind_speed_10m',
    hourUnit: 'km/h', dailyUnit: 'km/h', axis: 'Wind speed (km/h)',
    aggs: [['mean', 'Daily mean', 'wind_speed_10m_mean'], ['max', 'Daily max', 'wind_speed_10m_max']],
  },
  solar: {
    label: 'Solar', metricVar: 'shortwave_radiation', hourly: 'shortwave_radiation',
    hourUnit: 'W/m²', dailyUnit: 'W/m²', axis: 'Solar (W/m²)',
    aggs: [['mean', 'Daily mean', 'shortwave_radiation_mean']],
  },
  rain: {
    label: 'Rain', metricVar: 'precipitation', hourly: 'precipitation',
    hourUnit: 'mm/h', dailyUnit: 'mm', axis: 'Rain (mm/h)',
    aggs: [['sum', 'Daily total', 'precipitation_sum']],
  },
};

const COLORS = {
  era5: '#4ade80',
  latest: '#8b5cf6',
  earlier: '#3b82f6',
  older: '#22d3ee',
  mean: '#f1f5f9',
};

function SkyLineChart({ width, height, points, series, unit, yLabel, delta, clampZero = false }) {
  const [hover, setHover] = useState(null);
  const m = { l: 58, r: 18, t: 14, b: 34 };
  const pw = Math.max(10, width - m.l - m.r);
  const ph = Math.max(10, height - m.t - m.b);
  const n = points.length;
  const vals = series.flatMap((s) => s.values).filter(isNum);

  if (!n || !vals.length) {
    return <div className="sg-chart-empty">No values in this selected range.</div>;
  }

  let lo = Math.min(...vals);
  let hi = Math.max(...vals);
  if (delta) {
    lo = Math.min(lo, 0);
    hi = Math.max(hi, 0);
  }
  const floorZero = clampZero && !delta && lo >= 0;
  if (floorZero) lo = 0;
  if (lo === hi) {
    const d = Math.abs(lo) * 0.05 || 1;
    lo -= d;
    hi += d;
    if (floorZero) lo = 0;
  }
  const pad = (hi - lo) * 0.12 || 1;
  if (!floorZero) lo -= pad;
  hi += pad;
  const ticks = niceTicks(lo, hi, 5);
  const y0 = ticks[0];
  const y1 = ticks[ticks.length - 1];
  const X = (i) => m.l + (n <= 1 ? pw / 2 : (i * pw) / (n - 1));
  const Y = (v) => m.t + ph - ((v - y0) / (y1 - y0 || 1)) * ph;
  const tickEvery = pw > 620 ? 6 : 12;
  const yDigits = Math.abs(y1 - y0) < 2.5 ? 2 : 1;
  const tickLabel = (i) => (points[i].hour === 0 ? dayLabel(points[i].date) : `${pad2(points[i].hour)}:00`);

  const onMove = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * width;
    const idx = Math.round(((px - m.l) / (pw || 1)) * (n - 1));
    setHover(Math.max(0, Math.min(n - 1, idx)));
  };

  const tipLeft = hover != null ? Math.max(8, Math.min(Math.max(8, width - 205), X(hover) + 14)) : 0;

  return (
    <div className="sg-chart-inner">
      <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} role="img" aria-label={`Forecast chart: ${yLabel}`}>
        {ticks.map((t, i) => (
          <g key={`t${i}`}>
            <line x1={m.l} x2={width - m.r} y1={Y(t)} y2={Y(t)} stroke="#1f2c45" strokeWidth="1" />
            <text x={m.l - 9} y={Y(t) + 3.5} textAnchor="end" fill="#8b96ae" fontSize="10" fontFamily="Inter, sans-serif">
              {Number(t).toFixed(yDigits)}
            </text>
          </g>
        ))}
        {delta && (
          <line x1={m.l} x2={width - m.r} y1={Y(0)} y2={Y(0)} stroke="#475673" strokeWidth="1" />
        )}
        {points.map((p, i) => {
          if (i % tickEvery !== 0) return null;
          return (
            <text key={`x${i}`} x={X(i)} y={height - 10} textAnchor="middle" fill="#8b96ae" fontSize="10" fontFamily="Inter, sans-serif">
              {tickLabel(i)}
            </text>
          );
        })}
        <text
          transform={`rotate(-90 14 ${m.t + ph / 2})`}
          x="14"
          y={m.t + ph / 2}
          textAnchor="middle"
          fill="#7f8da8"
          fontSize="10.5"
          fontFamily="Inter, sans-serif"
        >
          {yLabel}
        </text>
        {series.map((s) => {
          const pts = s.values.map((v, i) => (isNum(v) ? [X(i), Y(v)] : null));
          const segs = [];
          let cur = [];
          pts.forEach((p, i) => {
            if (p) cur.push([p, i]);
            else if (cur.length) { segs.push(cur); cur = []; }
          });
          if (cur.length) segs.push(cur);
          const d = segs.map((seg) => seg.map(([p], k) => `${k ? 'L' : 'M'}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(' ')).join(' ');
          return (
            <path
              key={s.key}
              d={d}
              fill="none"
              stroke={s.color}
              strokeWidth="2.1"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeDasharray={s.dash || undefined}
            />
          );
        })}
        {hover != null && (
          <g pointerEvents="none">
            <line x1={X(hover)} x2={X(hover)} y1={m.t} y2={m.t + ph} stroke="#6b7a99" strokeWidth="1" strokeDasharray="4 4" />
            {series.map((s) => {
              const v = s.values[hover];
              if (!isNum(v)) return null;
              return (
                <circle key={s.key} cx={X(hover).toFixed(1)} cy={Y(v).toFixed(1)} r="4" fill={s.color} stroke="#0d1527" strokeWidth="1.6" />
              );
            })}
          </g>
        )}
        <rect
          x={m.l}
          y={m.t}
          width={pw}
          height={ph}
          fill="transparent"
          style={{ cursor: 'crosshair' }}
          onPointerMove={onMove}
          onPointerLeave={() => setHover(null)}
        />
      </svg>
      {hover != null && (
        <div className="sg-chart-tip" style={{ left: tipLeft, top: 8 }}>
          <div className="sg-tip-head">{points[hover].tip}</div>
          {series.map((s) => {
            const v = s.values[hover];
            if (!isNum(v)) return null;
            return (
              <div className="sg-tip-row" key={s.key}>
                <i style={{ background: s.color }} />
                <span>{s.name}</span>
                <b>{delta && v > 0 ? '+' : ''}{fmt(v, 2)} {unit}</b>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function buildMap(geo, focusId, W, H) {
  if (!geo) return null;
  const stateCode = String(focusId || '').split('-')[0];
  let x0 = Infinity; let y0 = Infinity; let x1 = -Infinity; let y1 = -Infinity;
  const walk = (c) => {
    if (typeof c[0] === 'number') {
      x0 = Math.min(x0, c[0]); x1 = Math.max(x1, c[0]);
      y0 = Math.min(y0, c[1]); y1 = Math.max(y1, c[1]);
    } else c.forEach(walk);
  };
  const inFocus = (p) => p.region_id === stateCode || p.region_id.startsWith(`${stateCode}-`);
  geo.features.forEach((f) => { if (inFocus(f.properties)) walk(f.geometry.coordinates); });
  if (!isFinite(x0)) {
    geo.features.forEach((f) => walk(f.geometry.coordinates));
  }
  const midLat = (y0 + y1) / 2;
  const kx = Math.cos((midLat * Math.PI) / 180) || 1;
  const pad = 22;
  const sx = x1 - x0;
  const sy = y1 - y0;
  const sc = Math.min((W - pad * 2) / (sx * kx || 1), (H - pad * 2) / (sy || 1));
  const ox = (W - sx * kx * sc) / 2;
  const oy = (H - sy * sc) / 2;
  const proj = (lon, lat) => [ox + (lon - x0) * kx * sc, oy + (y1 - lat) * sc];
  const ring = (r) => `M${r.map((c) => { const p = proj(c[0], c[1]); return `${p[0].toFixed(1)} ${p[1].toFixed(1)}`; }).join('L')}Z`;
  const geom = (g) => (g.type === 'Polygon' ? [g.coordinates] : g.coordinates).map((poly) => poly.map(ring).join('')).join('');
  const paths = geo.features.map((f) => ({
    id: f.properties.region_id, name: f.properties.name, level: f.properties.level, state: f.properties.state, d: geom(f.geometry),
  }));
  const order = (p) => (p.id === stateCode ? 2 : p.id.startsWith(`${stateCode}-`) ? 3 : 1);
  paths.sort((a, b) => order(a) - order(b));
  return { paths, stateCode };
}

function RangeSlider({ count, range, onChange, labels }) {
  const ref = useRef(null);
  const drag = useRef(null);
  const max = Math.max(1, count - 1);
  const [a, b] = range;

  const idxFromX = (clientX) => {
    const r = ref.current.getBoundingClientRect();
    const t = Math.max(0, Math.min(1, (clientX - r.left) / (r.width || 1)));
    return Math.round(t * max);
  };

  const startDrag = (e) => {
    const idx = idxFromX(e.clientX);
    const which = Math.abs(idx - a) <= Math.abs(idx - b) ? 0 : 1;
    drag.current = which;
    e.currentTarget.setPointerCapture(e.pointerId);
    if (which === 0) onChange([Math.min(idx, b), b]);
    else onChange([a, Math.max(idx, a)]);
  };

  const moveDrag = (e) => {
    if (drag.current == null) return;
    const idx = idxFromX(e.clientX);
    if (drag.current === 0) onChange([Math.min(idx, b), b]);
    else onChange([a, Math.max(idx, a)]);
  };

  const endDrag = () => { drag.current = null; };

  return (
    <div className="sg-slider-wrap">
      <div
        className="sg-slider"
        ref={ref}
        role="slider"
        aria-label="Time range slider"
        aria-valuemin={0}
        aria-valuemax={max}
        aria-valuenow={a}
        tabIndex={0}
        onPointerDown={startDrag}
        onPointerMove={moveDrag}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        onKeyDown={(e) => {
          if (e.key === 'ArrowLeft') onChange([Math.max(0, a - 1), b]);
          if (e.key === 'ArrowRight') onChange([Math.min(b, a + 1), b]);
        }}
      >
        <div className="sg-slider-track" />
        <div className="sg-slider-fill" style={{ left: `${(a / max) * 100}%`, right: `${100 - (b / max) * 100}%` }} />
        <span className="sg-slider-thumb" style={{ left: `${(a / max) * 100}%` }} />
        <span className="sg-slider-thumb" style={{ left: `${(b / max) * 100}%` }} />
      </div>
      <div className="sg-slider-labels">
        <span>{labels ? labels(a) : ''}</span>
        <span>{labels ? labels(b) : ''}</span>
      </div>
    </div>
  );
}

export default function Overview({ meta, region, setRegion }) {
  const states = useMemo(() => {
    const order = ['MH', ...meta.states.map((s) => s.region_id).filter((id) => id !== 'MH')];
    return order.map((id) => meta.states.find((s) => s.region_id === id)).filter(Boolean);
  }, [meta.states]);
  const districts = meta.districts;
  const days = useMemo(() => listDates(meta.dates.data_lo, meta.dates.data_hi), [meta.dates.data_lo, meta.dates.data_hi]);
  const defaultDay = days.includes('2026-12-10') ? '2026-12-10' : days[Math.floor(days.length / 2)];
  const defaultWinStart = (() => {
    const idx = days.indexOf('2026-12-09');
    return Math.min(Math.max(0, idx >= 0 ? idx : 0), Math.max(0, days.length - 2));
  })();

  const [tabs, setTabs] = useState(() => states.map((s) => s.region_id));
  const [variable, setVariable] = useState('temperature');
  const [agg, setAgg] = useState('mean');
  const [winStart, setWinStart] = useState(defaultWinStart);
  const [day, setDay] = useState(defaultDay);
  const [mapTab, setMapTab] = useState('map');
  const [zoom, setZoom] = useState(1);
  const [chartMode, setChartMode] = useState('data');
  const [chartFull, setChartFull] = useState(false);
  const [showMean, setShowMean] = useState(true);
  const [vis, setVis] = useState({ era5: true, latest: true, earlier: true, older: true });
  const [range, setRange] = useState([0, 47]);
  const [heatTab, setHeatTab] = useState('dev');
  const [heatAgg, setHeatAgg] = useState('daily');

  const [seriesPack, setSeriesPack] = useState(null);
  const [seriesErr, setSeriesErr] = useState(null);
  const [hourlyPack, setHourlyPack] = useState(null);
  const [hourlyErr, setHourlyErr] = useState(null);
  const [mv, setMv] = useState(null);
  const [mapErr, setMapErr] = useState(null);

  const v = VARS[variable];
  const metric = (v.aggs.find((a) => a[0] === agg) || v.aggs[0])[2];
  const hourlyVar = v.hourly;
  const stateId = String(region || 'MH').split('-')[0];
  const regionObj = meta.regions.find((r) => r.region_id === region) || meta.regions.find((r) => r.region_id === stateId) || meta.regions[0];
  const regionName = regionObj?.name || region || 'MH';

  const winDays = useMemo(() => [days[winStart], days[Math.min(days.length - 1, winStart + 1)]].filter(Boolean), [days, winStart]);
  const d0 = winDays[0];
  const d1 = winDays[1];

  const presets = useMemo(() => Object.fromEntries((meta.as_of_presets || []).map((p) => [p.key, p.value])), [meta.as_of_presets]);
  const earlierDailyAsOf = presets.mid_period || presets.before_latest_run || '';
  const olderDailyAsOf = useMemo(() => shiftDayTime(earlierDailyAsOf, -1), [earlierDailyAsOf]);

  const hourlyAsOf = useMemo(() => {
    const endDay = winDays[winDays.length - 1] || meta.dates.hi;
    const elig = meta.runs.filter((r) => r.issue_ts.slice(0, 10) <= endDay);
    const r1 = elig[elig.length - 1];
    const r2 = elig[elig.length - 2];
    return {
      earlier: r1 ? minusSecond(r1.known_ts) : null,
      older: r2 ? minusSecond(r2.known_ts) : null,
    };
  }, [winDays, meta.runs, meta.dates.hi]);

  const geoLoad = useLoad(() => fetchCached('weatherGeo', () => api('/api/weather/regions.geojson')), []);
  const geo = geoLoad.data;

  useEffect(() => {
    let alive = true;
    setMapErr(null);
    api('/api/weather/map_values', { metric, date: day }).then(
      (d) => { if (alive) setMv(d); },
      (e) => { if (alive) { setMapErr(e); setMv(null); } },
    );
    return () => { alive = false; };
  }, [metric, day]);

  useEffect(() => {
    let alive = true;
    setSeriesErr(null);
    const base = { region, metric, start: meta.dates.data_lo, end: meta.dates.data_hi };
    const get = (asOf) => api('/api/weather/series', asOf ? { ...base, as_of: asOf } : base);
    Promise.all([
      get(null),
      earlierDailyAsOf ? get(earlierDailyAsOf) : Promise.resolve(null),
      olderDailyAsOf ? get(olderDailyAsOf) : Promise.resolve(null),
    ]).then(
      ([current, earlier, older]) => { if (alive) setSeriesPack({ current, earlier, older }); },
      (e) => { if (alive) { setSeriesErr(e); setSeriesPack(null); } },
    );
    return () => { alive = false; };
  }, [region, metric, meta.dates.data_lo, meta.dates.data_hi, earlierDailyAsOf, olderDailyAsOf]);

  useEffect(() => {
    if (!d0 || !d1) return undefined;
    let alive = true;
    setHourlyErr(null);
    const grab = (d, asOf) => api('/api/weather/hourly', { region, variable: hourlyVar, date: d, ...(asOf ? { as_of: asOf } : {}) });
    Promise.all([
      Promise.all([grab(d0), grab(d1)]),
      hourlyAsOf.earlier ? Promise.all([grab(d0, hourlyAsOf.earlier), grab(d1, hourlyAsOf.earlier)]) : Promise.resolve([null, null]),
      hourlyAsOf.older ? Promise.all([grab(d0, hourlyAsOf.older), grab(d1, hourlyAsOf.older)]) : Promise.resolve([null, null]),
    ]).then(
      ([latest, earlier, older]) => { if (alive) setHourlyPack({ latest, earlier, older }); },
      (e) => { if (alive) { setHourlyErr(e); setHourlyPack(null); } },
    );
    return () => { alive = false; };
  }, [region, hourlyVar, d0, d1, hourlyAsOf.earlier, hourlyAsOf.older]);

  useEffect(() => {
    setRange([0, Math.max(1, winDays.length * 24 - 1)]);
  }, [d0, d1, winDays.length]);

  useEffect(() => {
    if (zoom !== 1) setZoom(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stateId]);

  const points = useMemo(() => {
    const out = [];
    winDays.forEach((d, di) => {
      const latestH = hourlyPack?.latest?.[di]?.hours || [];
      const earlierH = hourlyPack?.earlier?.[di]?.hours || [];
      const olderH = hourlyPack?.older?.[di]?.hours || [];
      for (let i = 0; i < 24; i += 1) {
        const h = latestH[i];
        const he = earlierH[i];
        const ho = olderH[i];
        out.push({
          date: d,
          hour: i,
          tip: `${dayLabel(d)} · ${pad2(i)}:30 IST`,
          actual: h?.actual?.value ?? null,
          actualKnown: h?.actual?.known_ts ?? null,
          latest: h?.forecast?.value ?? null,
          earlier: he?.forecast?.value ?? null,
          older: ho?.forecast?.value ?? null,
          latestIssue: h?.forecast?.issue_ts ?? null,
          earlierIssue: he?.forecast?.issue_ts ?? null,
          olderIssue: ho?.forecast?.issue_ts ?? null,
        });
      }
    });
    return out;
  }, [hourlyPack, winDays]);

  const maxIdx = Math.max(1, points.length - 1);
  const r0 = Math.max(0, Math.min(range[0], maxIdx));
  const r1 = Math.max(r0, Math.min(range[1], maxIdx));
  const viewPoints = points.slice(r0, r1 + 1);

  const meanRaw = (p) => {
    const vals = [p.latest, p.earlier, p.older].filter(isNum);
    return vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
  };

  const deltaMode = chartMode === 'delta';
  const chartSeries = [
    {
      key: 'era5', name: 'ERA5 final', color: COLORS.era5,
      values: viewPoints.map((p) => (deltaMode ? null : p.actual)),
    },
    {
      key: 'latest', name: 'IFS latest', color: COLORS.latest,
      values: viewPoints.map((p) => (p.latest == null ? null : (deltaMode ? (p.actual == null ? null : p.latest - p.actual) : p.latest))),
    },
    {
      key: 'earlier', name: 'IFS earlier', color: COLORS.earlier,
      values: viewPoints.map((p) => (p.earlier == null ? null : (deltaMode ? (p.actual == null ? null : p.earlier - p.actual) : p.earlier))),
    },
    {
      key: 'older', name: 'IFS older', color: COLORS.older,
      values: viewPoints.map((p) => (p.older == null ? null : (deltaMode ? (p.actual == null ? null : p.older - p.actual) : p.older))),
    },
    {
      key: 'mean', name: 'Forecast mean', color: COLORS.mean, dash: '7 5',
      values: viewPoints.map((p) => {
        const mean = meanRaw(p);
        if (mean == null) return null;
        if (!deltaMode) return mean;
        return p.actual == null ? null : mean - p.actual;
      }),
    },
  ].filter((s) => (s.key === 'era5' ? vis.era5 && !deltaMode : s.key === 'mean' ? showMean : vis[s.key]));

  const issueOf = (field) => {
    for (let i = viewPoints.length - 1; i >= 0; i -= 1) {
      if (viewPoints[i][field]) return viewPoints[i][field];
    }
    return null;
  };
  const era5Known = points.find((p) => p.actualKnown)?.actualKnown || '';
  const legendItems = [
    { key: 'era5', name: 'ERA5 final', sub: era5Known ? era5Known.slice(0, 10) : 'reanalysis', color: COLORS.era5, off: !vis.era5 || deltaMode },
    { key: 'latest', name: 'IFS latest', sub: issueOf('latestIssue') ? `run ${runLabel(issueOf('latestIssue'))}` : 'latest run', color: COLORS.latest, off: !vis.latest },
    { key: 'earlier', name: 'IFS earlier', sub: issueOf('earlierIssue') ? `run ${runLabel(issueOf('earlierIssue'))}` : 'earlier run', color: COLORS.earlier, off: !vis.earlier },
    { key: 'older', name: 'IFS older', sub: issueOf('olderIssue') ? `run ${runLabel(issueOf('olderIssue'))}` : 'older run', color: COLORS.older, off: !vis.older },
    { key: 'mean', name: 'Forecast mean', sub: 'mean of IFS runs', color: COLORS.mean, dash: true, off: !showMean, mean: true },
  ];

  const modelRows = [
    { key: 'latest', label: 'IFS latest', source: 'latest', field: 'forecast', hint: 'IFS latest run for each hour' },
    { key: 'earlier', label: 'IFS earlier', source: 'earlier', field: 'forecast', hint: 'IFS forecast as known before the newest run' },
    { key: 'older', label: 'IFS older', source: 'older', field: 'forecast', hint: 'IFS forecast from two runs earlier' },
    { key: 'era5', label: 'ERA5 final', source: 'latest', field: 'actual', hint: 'ERA5 final reanalysis (observed)' },
    { key: 'gfs', label: 'GFS (skill)', source: null, field: null, hint: 'NOAA GFS comparison sample: verification only, one bundled run' },
  ];

  const toggles = (key) => {
    if (key === 'gfs') return;
    setVis((s) => ({ ...s, [key]: !s[key] }));
  };

  const [mapBoxRef, mapW] = useWidth();
  const [chartRef, chartW] = useWidth();
  const W = Math.max(260, Math.round(mapW || 330));
  const H = 256;
  const map = useMemo(() => buildMap(geo, region, W, H), [geo, region, W]);
  const valBy = useMemo(() => new Map((mv?.values || []).map((x) => [x.region_id, x])), [mv]);
  const unitDaily = mv?.info?.unit || v.dailyUnit;
  const zoomBox = map && (() => {
    const vw = W / zoom;
    const vh = H / zoom;
    return `${(W - vw) / 2} ${(H - vh) / 2} ${vw} ${vh}`;
  })();

  const actualBy = useMemo(() => new Map((seriesPack?.current?.actual || []).map((a) => [a.date, a])), [seriesPack]);
  const forecastMap = (pack) => new Map((pack?.forecast || []).map((f) => [f.date, f]));
  const latestBy = useMemo(() => forecastMap(seriesPack?.current), [seriesPack]);
  const earlierBy = useMemo(() => forecastMap(seriesPack?.earlier), [seriesPack]);
  const olderBy = useMemo(() => forecastMap(seriesPack?.older), [seriesPack]);

  const actualDates = seriesPack?.current?.actual?.map((a) => a.date) || [];
  const dailyDates = (seriesPack?.current?.actual || []).filter((a) => !String(a.flag || '').includes('PARTIAL_DAY')).map((a) => a.date);
  const heatDates = heatAgg === 'full' ? actualDates : dailyDates;

  const heatRows = heatTab === 'dev'
    ? [
      { key: 'latest', name: 'IFS latest', sub: 'latest run per day', map: latestBy },
      { key: 'earlier', name: 'IFS earlier', sub: `as of ${runLabel(earlierDailyAsOf)}`, map: earlierBy },
      { key: 'older', name: 'IFS older', sub: `as of ${runLabel(olderDailyAsOf)}`, map: olderBy },
    ]
    : [
      { key: 'earlier', name: 'IFS earlier', sub: `vs latest · as of ${runLabel(earlierDailyAsOf)}`, map: earlierBy, base: latestBy },
      { key: 'older', name: 'IFS older', sub: `vs latest · as of ${runLabel(olderDailyAsOf)}`, map: olderBy, base: latestBy },
    ];

  const heatData = heatRows.map((row) => ({
    ...row,
    cells: heatDates.map((d) => {
      if (heatTab === 'dev') {
        const fc = row.map.get(d);
        const ac = actualBy.get(d);
        const val = fc && ac && isNum(fc.value) && isNum(ac.value) ? fc.value - ac.value : null;
        return {
          value: val,
          title: val == null ? 'No forecast or reanalysis value for this day'
            : `${row.name} · ${dayLabel(d)}: forecast ${fmt(fc.value, 2)} ${unitDaily}, ERA5 ${fmt(ac.value, 2)} ${unitDaily}, deviation ${val >= 0 ? '+' : ''}${fmt(val, 2)} ${unitDaily}`,
        };
      }
      const fc = row.map.get(d);
      const base = row.base.get(d);
      const val = fc && base && isNum(fc.value) && isNum(base.value) ? fc.value - base.value : null;
      return {
        value: val,
        title: val == null ? 'No comparable forecast runs for this day'
          : `${row.name} · ${dayLabel(d)}: ${fmt(fc.value, 2)} vs latest ${fmt(base.value, 2)} ${unitDaily}, difference ${val >= 0 ? '+' : ''}${fmt(val, 2)} ${unitDaily}`,
      };
    }),
  }));
  const heatMax = Math.max(0.0001, ...heatData.flatMap((r) => r.cells.map((c) => (isNum(c.value) ? Math.abs(c.value) : 0))));

  const toggleTab = (id) => {
    if (id === region) return;
    if (id === stateId && region !== stateId) {
      setRegion(stateId);
    } else {
      setRegion(id);
    }
  };

  const activeTabId = tabs.includes(region) ? region : (tabs.includes(stateId) ? stateId : tabs[0]);
  const regionLabelOf = (id) => meta.regions.find((r) => r.region_id === id)?.name || id;

  const addTab = () => {
    let next = null;
    if (String(region).includes('-') && !tabs.includes(region)) next = region;
    if (!next && tabs.length < 8) {
      const d = districts.find((x) => x.region_id.startsWith(`${stateId}-`) && !tabs.includes(x.region_id));
      if (d) next = d.region_id;
    }
    if (next) setTabs((t) => [...t, next]);
    else {
      const s = states.find((x) => !tabs.includes(x.region_id));
      if (s) setTabs((t) => [...t, s.region_id]);
    }
  };

  const chooseVar = (k) => {
    setVariable(k);
    setAgg(VARS[k].aggs[0][0]);
  };

  const resetLayout = () => {
    setVariable('temperature');
    setAgg('mean');
    setDay(defaultDay);
    setWinStart(defaultWinStart);
    setChartMode('data');
    setChartFull(false);
    setShowMean(true);
    setVis({ era5: true, latest: true, earlier: true, older: true });
    setHeatTab('dev');
    setHeatAgg('daily');
    setMapTab('map');
    setZoom(1);
    setTabs(states.map((s) => s.region_id));
  };

  const shiftWin = (delta) => {
    const next = Math.max(0, Math.min(Math.max(0, days.length - 2), winStart + delta));
    setWinStart(next);
    setDay(days[next]);
  };

  const selectDay = (d) => {
    setDay(d);
    const idx = days.indexOf(d);
    if (idx >= 0) {
      if (idx > winStart + 1) setWinStart(Math.min(Math.max(0, days.length - 2), idx - 1));
      if (idx < winStart) setWinStart(Math.max(0, Math.min(days.length - 2, idx)));
    }
  };

  const downloadPng = () => {
    const svgEl = document.querySelector('#sg-chart-export svg');
    if (!svgEl) return;
    try {
      const clone = svgEl.cloneNode(true);
      clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
      const bbox = svgEl.getBoundingClientRect();
      const cw = Math.max(300, Math.round(bbox.width || 900));
      const ch = Math.max(200, Math.round(bbox.height || 320));
      const data = new XMLSerializer().serializeToString(clone);
      const img = new Image();
      img.onload = () => {
        const scale = 2;
        const canvas = document.createElement('canvas');
        canvas.width = cw * scale;
        canvas.height = ch * scale;
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#0e1729';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        const a = document.createElement('a');
        a.download = `skygrid-${region}-${variable}-${day}.png`;
        a.href = canvas.toDataURL('image/png');
        a.click();
      };
      img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(data)}`;
    } catch (e) { /* ignore export errors */ }
  };

  const unitColor = (val) => {
    if (!isNum(val)) return { background: '#2a344b', color: '#7c88a2' };
    const t = Math.min(1, Math.max(0.16, Math.abs(val) / heatMax));
    const alpha = (0.28 + 0.62 * t).toFixed(2);
    return { background: val >= 0 ? `rgba(214, 58, 128, ${alpha})` : `rgba(56, 108, 226, ${alpha})`, color: '#ffffff' };
  };

  const heatText = (val) => {
    if (!isNum(val)) return 'N/A';
    const digits = Math.abs(val) >= 100 ? 0 : 1;
    return `${val >= 0 ? '+' : '-'}${Math.abs(val).toFixed(digits)}`;
  };

  const stateTabs = tabs;
  const badSeries = seriesErr || hourlyErr;

  return (
    <div className="sg-dashboard">
      <div className="sg-tabsrow">
        <div className="sg-tabs" role="tablist" aria-label="Region tabs">
          {stateTabs.map((id) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={activeTabId === id}
              className={`sg-tab ${activeTabId === id ? 'on' : ''}`}
              onClick={() => toggleTab(id)}
            >
              {activeTabId === id && <span className="sg-tab-dot" />}
              {regionLabelOf(id)}{String(id).includes('-') ? '' : ' Dashboard'}
            </button>
          ))}
        </div>
        <button type="button" className="sg-addtab" title="Add a region tab" aria-label="Add a region tab" onClick={addTab}>+</button>
      </div>

      <div className="sg-filters">
        <div className="sg-filter-group">
          <span className="sg-filter-label">Variable</span>
          <div className="sg-seg" role="tablist" aria-label="Variable">
            {Object.entries(VARS).map(([k, info]) => (
              <button key={k} type="button" className={variable === k ? 'on' : ''} onClick={() => chooseVar(k)}>{info.label}</button>
            ))}
          </div>
        </div>
        <div className="sg-filter-group">
          <span className="sg-filter-label">Aggregation</span>
          <select
            className="sg-select"
            aria-label="Aggregation"
            value={agg}
            onChange={(e) => {
              const nextAgg = e.target.value;
              setAgg(nextAgg);
            }}
          >
            {v.aggs.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </div>
        <div className="sg-filter-group">
          <span className="sg-filter-label">State</span>
          <select className="sg-select" aria-label="State" value={stateId} onChange={(e) => setRegion(e.target.value)}>
            {states.map((s) => <option key={s.region_id} value={s.region_id}>{s.name}</option>)}
          </select>
        </div>
        <div className="sg-filter-spacer" />
        <button type="button" className="sg-btn ghost" title="4 cards: Forecast runs, Regions, Charts and Heatmap">
          <span className="sg-mini-ico">▦</span> Cards (4)
        </button>
        <button type="button" className="sg-btn" onClick={resetLayout} title="Reset all dashboard controls">
          <span className="sg-mini-ico">↺</span> Reset Layout
        </button>
      </div>

      <div className="sg-grid">
        <div className="sg-col-left">
          <section className="sg-card">
            <div className="sg-card-head">
              <h3>Models</h3>
              <button type="button" className="sg-minibtn" onClick={() => { setVis({ era5: true, latest: true, earlier: true, older: true }); setWinStart(defaultWinStart); setDay(defaultDay); }}>
                ↺ Reset
              </button>
            </div>

            <div className="sg-cal">
              <div className="sg-cal-head">
                <button type="button" aria-label="Previous day" onClick={() => shiftWin(-1)} disabled={winStart <= 0}>‹</button>
                <span>{monthLabel(d0)}</span>
                <button type="button" aria-label="Next day" onClick={() => shiftWin(1)} disabled={winStart >= Math.max(0, days.length - 2)}>›</button>
              </div>
              <div className="sg-cal-days">
                {winDays.map((d) => (
                  <button key={d} type="button" className={`sg-cal-day ${day === d ? 'on' : ''}`} onClick={() => selectDay(d)}>
                    {Number(d.slice(8, 10))}
                  </button>
                ))}
                <span className="sg-cal-note">{winDays.map((d) => dayLabel(d)).join(' – ')}</span>
              </div>
            </div>

            <div className="sg-model-grid">
              <div className="sg-model-row head">
                <span className="sg-time-label">Time (IST)</span>
                {winDays.map((d) => [0, 6, 12, 18].map((h) => (
                  <span className="sg-hour-label" key={`${d}-${h}`}>{pad2(h)}</span>
                )))}
              </div>
              {modelRows.map((row) => {
                const active = row.key === 'gfs' ? false : (row.key === 'era5' ? vis.era5 : vis[row.key]);
                return (
                  <div className="sg-model-row" key={row.key}>
                    <button
                      type="button"
                      className={`sg-model-pill ${active ? 'on' : 'off'}`}
                      disabled={row.key === 'gfs'}
                      title={row.hint}
                      onClick={() => toggles(row.key)}
                    >
                      {row.label}
                    </button>
                    {winDays.map((d, di) => [0, 6, 12, 18].map((h, hi) => {
                      let on = false;
                      if (row.source) {
                        const res = hourlyPack?.[row.source]?.[di];
                        const cell = res?.hours?.[h];
                        on = !!cell?.[row.field];
                      }
                      return (
                        <span
                          key={`${d}-${h}`}
                          className={`sg-dot ${on ? 'on' : ''}`}
                          title={row.key === 'gfs' ? row.hint : `${row.label} · ${dayLabel(d)} ${pad2(h)}:00 IST · ${on ? 'available' : 'not available'}`}
                          aria-hidden="true"
                        />
                      );
                    }))}
                  </div>
                );
              })}
            </div>
            <p className="sg-card-note">Pink dot = available for that hour. Click a model name to show or hide its line.</p>
          </section>

          <section className="sg-card">
            <div className="sg-card-head">
              <h3>Regions <span className="sg-count">(54 regions)</span> <span className="sg-selected-dot">•</span> <span className="sg-selected-code">{region}</span> selected</h3>
              <div className="sg-head-tools">
                <button type="button" className="sg-linkbtn" onClick={() => { setRegion(stateId); setZoom(1); }}>Clear</button>
                <span className="sg-dots" aria-hidden="true">⋮</span>
              </div>
            </div>
            <div className="sg-mapsub">
              <button type="button" className={mapTab === 'map' ? 'on' : ''} onClick={() => setMapTab('map')}>Map</button>
              <button type="button" className={mapTab === 'list' ? 'on' : ''} onClick={() => setMapTab('list')}>List</button>
            </div>

            {mapTab === 'map' && (
              <div className="sg-map-box" ref={mapBoxRef}>
                {mapErr && <div className="sg-map-msg err">{mapErr.message}</div>}
                {geoLoad.error && <div className="sg-map-msg err">{geoLoad.error.message}</div>}
                {!geo && !geoLoad.error && <div className="sg-map-msg">Loading map…</div>}
                {geo && map && (
                  <svg viewBox={zoomBox || `0 0 ${W} ${H}`} preserveAspectRatio="xMidYMid meet" role="img" aria-label={`Map of ${regionName}`}>
                    {map.paths.map((p) => {
                      const isFocusState = p.id === map.stateCode;
                      const isFocusDistrict = p.id.startsWith(`${map.stateCode}-`);
                      const isSelected = p.id === region;
                      let fill = '#263552';
                      let opacity = 0.95;
                      if (isFocusState) fill = '#8e3d6d';
                      if (isFocusDistrict) fill = '#d95895';
                      if (isSelected) fill = '#f06ba8';
                      if (!valBy.has(p.id) && (isFocusState || isFocusDistrict)) opacity = isSelected ? 1 : 0.92;
                      const pv = valBy.get(p.id);
                      const tip = `${p.name}${p.level === 'district' ? ` · ${p.state}` : ' (state)'}${pv && isNum(pv.value) ? `: ${fmt(pv.value, 2)} ${unitDaily}` : ''}`;
                      return (
                        <path
                          key={p.id}
                          d={p.d}
                          fill={fill}
                          fillOpacity={opacity}
                          stroke={isSelected ? '#ffe1ee' : '#0b1222'}
                          strokeWidth={isSelected ? 1.3 : 0.7}
                          onClick={() => setRegion(p.id)}
                          className={isSelected ? 'sel' : ''}
                        >
                          <title>{tip}</title>
                        </path>
                      );
                    })}
                  </svg>
                )}
                <div className="sg-map-zoom">
                  <button type="button" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(2.6, +(z + 0.3).toFixed(2)))}>+</button>
                  <button type="button" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(1, +(z - 0.3).toFixed(2)))}>−</button>
                </div>
                <div className="sg-map-brand"><span className="sg-map-mark">◉</span> SkyGrid</div>
                <div className="sg-map-info" title="geoBoundaries ADM1 + ADM2 · 54 regions (4 states, 50 districts) · click to select">i</div>
                {mapErr && null}
              </div>
            )}

            {mapTab === 'list' && (
              <div className="sg-region-list">
                {states.map((s) => {
                  const ds = districts.filter((d) => d.region_id.startsWith(`${s.region_id}-`));
                  const rows = [s, ...ds];
                  return (
                    <div key={s.region_id} className="sg-region-group">
                      <div className="sg-region-group-title">{s.name}</div>
                      {rows.map((r) => {
                        const pv = valBy.get(r.region_id);
                        return (
                          <button
                            key={r.region_id}
                            type="button"
                            className={`sg-region-row ${region === r.region_id ? 'on' : ''}`}
                            onClick={() => setRegion(r.region_id)}
                          >
                            <span>{r.name}{r.level === 'district' ? <em>district</em> : <em>state</em>}</span>
                            <b>{pv && isNum(pv.value) ? `${fmt(pv.value, 1)} ${unitDaily}` : '—'}</b>
                          </button>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>

        <div className="sg-col-right">
          <section className="sg-card">
            <div className="sg-card-head">
              <h3>Charts <span className="sg-count">-</span> {regionName}</h3>
              <div className="sg-head-tools">
                <div className="sg-seg small" role="tablist" aria-label="Chart mode">
                  <button type="button" className={chartMode === 'data' ? 'on' : ''} onClick={() => setChartMode('data')}>Data</button>
                  <button type="button" className={chartMode === 'delta' ? 'on' : ''} onClick={() => setChartMode('delta')}>Delta</button>
                </div>
                <button
                  type="button"
                  className={`sg-iconbtn ${showMean ? 'active' : ''}`}
                  title="Show or hide forecast mean line"
                  aria-label="Show or hide forecast mean line"
                  onClick={() => setShowMean((s) => !s)}
                >
                  ⚙
                </button>
                <button
                  type="button"
                  className={`sg-iconbtn text ${chartFull ? 'active' : ''}`}
                  title="Expand chart"
                  onClick={() => setChartFull((s) => !s)}
                >
                  ⤢ {chartFull ? 'Compact' : 'Full'}
                </button>
                <button type="button" className="sg-iconbtn text" title="Download chart as PNG" onClick={downloadPng}>
                  ⇩ PNG
                </button>
              </div>
            </div>

            <div className="sg-legend">
              {legendItems.map((item) => (
                <button
                  key={item.key}
                  type="button"
                  className={`sg-legend-item ${item.off ? 'off' : ''}`}
                  title={item.mean ? 'Click to show or hide the mean line' : 'Click to show or hide this line'}
                  onClick={() => {
                    if (item.mean) setShowMean((s) => !s);
                    else if (!deltaMode || item.key !== 'era5') setVis((s) => ({ ...s, [item.key]: !s[item.key] }));
                  }}
                >
                  <i style={{ background: item.color }} />
                  <span><b>{item.name}</b> | {item.sub}</span>
                </button>
              ))}
            </div>

            {badSeries && <div className="sg-inline-err">{String(badSeries.message || badSeries)}</div>}
            <div id="sg-chart-export" className="sg-chart" ref={chartRef}>
              {!hourlyPack && !hourlyErr && <div className="sg-chart-empty">Loading hourly forecast and reanalysis…</div>}
              {hourlyErr && <div className="sg-chart-empty">No chart data for this selection.</div>}
              {hourlyPack && viewPoints.length > 0 && chartW > 40 && (
                <SkyLineChart
                  width={chartW}
                  height={chartFull ? 430 : 300}
                  points={viewPoints}
                  series={chartSeries}
                  unit={v.hourUnit}
                  yLabel={deltaMode ? `Δ vs ERA5 (${v.hourUnit})` : v.axis}
                  delta={deltaMode}
                  clampZero={variable !== 'temperature'}
                />
              )}
            </div>

            <RangeSlider
              count={Math.max(2, points.length)}
              range={[r0, r1]}
              onChange={(next) => setRange(next)}
              labels={(idx) => (points[Math.min(points.length - 1, Math.max(0, idx))] ? points[Math.min(points.length - 1, Math.max(0, idx))].tip : '')}
            />
            <div className="sg-slider-hint">
              <span>{d0 ? dayLabel(d0) : ''} → {d1 ? dayLabel(d1) : ''}</span>
              <span>{points.length ? `${r0 + 1}–${r1 + 1} of ${points.length} hours` : ''}</span>
              <span>Click a model name on the left to compare runs</span>
            </div>
          </section>

          <section className="sg-card">
            <div className="sg-card-head">
              <h3>Heatmap</h3>
              <span className="sg-dots" aria-hidden="true">⋮</span>
            </div>
            <div className="sg-heat-tabs" role="tablist" aria-label="Heatmap type">
              <button type="button" role="tab" aria-selected={heatTab === 'dev'} className={heatTab === 'dev' ? 'on' : ''} onClick={() => setHeatTab('dev')}>
                Heatmap Deviations
              </button>
              <button type="button" role="tab" aria-selected={heatTab === 'disagree'} className={heatTab === 'disagree' ? 'on' : ''} onClick={() => setHeatTab('disagree')}>
                Heatmap Disagreements
              </button>
            </div>
            <div className="sg-heat-controls">
              <span className="sg-filter-label">Aggregation</span>
              <div className="sg-seg small" role="tablist" aria-label="Heatmap aggregation">
                <button type="button" className={heatAgg === 'full' ? 'on' : ''} onClick={() => setHeatAgg('full')}>Full</button>
                <button type="button" className={heatAgg === 'daily' ? 'on' : ''} onClick={() => setHeatAgg('daily')}>Daily</button>
              </div>
            </div>
            {!seriesPack && !seriesErr && <div className="sg-chart-empty">Loading daily forecast vintages…</div>}
            {seriesErr && <div className="sg-inline-err">{String(seriesErr.message || seriesErr)}</div>}
            {seriesPack && heatDates.length > 0 && (
              <div className="sg-heat-wrap">
                <table className="sg-heat">
                  <thead>
                    <tr>
                      <th />
                      {heatDates.map((d) => <th key={d}>{dayLabel(d)}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {heatData.map((row) => (
                      <tr key={row.key}>
                        <th scope="row">
                          <b>{row.name}</b>
                          <span>{row.sub}</span>
                        </th>
                        {row.cells.map((cell, i) => (
                          <td key={`${row.key}-${heatDates[i]}`}>
                            <span className="sg-heat-cell" style={unitColor(cell.value)} title={cell.title}>
                              {heatText(cell.value)}
                            </span>
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <p className="sg-card-note">
              {heatTab === 'dev'
                ? 'Deviation = forecast minus ERA5 final. Positive is pink, negative is blue. N/A = no eligible forecast or value.'
                : 'Disagreement = earlier forecast minus the latest forecast. Positive is pink, negative is blue.'}
              {' '}Daily uses complete IST days only; Full includes partial edge days.
            </p>
          </section>
        </div>
      </div>
    </div>
  );
}

