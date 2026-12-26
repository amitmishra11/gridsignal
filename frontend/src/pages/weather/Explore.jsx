import { useEffect, useState } from 'react';
import { api } from '../../api';
import { addDays, dateShort, fmt, tsShort } from '../../format';
import { Callout, ErrorBox, Flags, Kpi, Skeleton, Table } from '../../components';
import { ChartFrame, Legend, LineChart } from '../../charts';

function RegionOptions({ meta }) {
  return (
    <>
      {meta.states.map((s) => {
        const districts = meta.districts.filter((d) => d.region_id.startsWith(`${s.region_id}-`));
        return (
          <optgroup label={s.name} key={s.region_id}>
            <option value={s.region_id}>{s.name} (state)</option>
            {districts.map((d) => <option key={d.region_id} value={d.region_id}>{d.name}</option>)}
          </optgroup>
        );
      })}
    </>
  );
}

export default function Explore({ meta }) {
  let saved = null;
  try { saved = window.sessionStorage.getItem('gs-explore-region'); } catch (e) { saved = null; }
  const initialRegion = saved && meta.regions.some((r) => r.region_id === saved) ? saved : 'TR';

  const [region, setRegion] = useState(initialRegion);
  const [metric, setMetric] = useState('temperature_2m_mean');
  const [start, setStart] = useState(meta.dates.lo);
  const [end, setEnd] = useState(meta.dates.hi);
  const [asOfSel, setAsOfSel] = useState('');
  const [custom, setCustom] = useState(`${meta.dates.lo}T06:00`);
  const [targetDay, setTargetDay] = useState(addDays(meta.dates.hi, 1));
  const [series, setSeries] = useState(null);
  const [err, setErr] = useState(null);
  const [vin, setVin] = useState(null);
  const [hVar, setHVar] = useState('temperature_2m');
  const [hDay, setHDay] = useState('2026-12-10');
  const [hourly, setHourly] = useState(null);

  const asOf = asOfSel === '' ? '' : asOfSel === '__custom' ? (custom.length === 16 ? `${custom}:00` : custom) : asOfSel;

  useEffect(() => {
    try { window.sessionStorage.removeItem('gs-explore-region'); } catch (e) { /* ignore */ }
  }, []);

  useEffect(() => {
    let alive = true;
    setErr(null);
    const p = { region, metric, start, end };
    if (asOf) p.as_of = asOf;
    api('/api/weather/series', p).then(
      (d) => { if (alive) setSeries(d); },
      (e) => { if (alive) { setErr(e); setSeries(null); } },
    );
    return () => { alive = false; };
  }, [region, metric, start, end, asOf]);

  useEffect(() => {
    let alive = true;
    setHourly(null);
    const p = { region, variable: hVar, date: hDay };
    if (asOf) p.as_of = asOf;
    api('/api/weather/hourly', p).then(
      (d) => { if (alive) setHourly(d); },
      () => { if (alive) setHourly({ hours: [], rule: '' }); },
    );
    return () => { alive = false; };
  }, [region, hVar, hDay, asOf]);

  useEffect(() => {
    let alive = true;
    setVin(null);
    const p = { region, metric, date: targetDay };
    if (asOf) p.as_of = asOf;
    api('/api/weather/vintages', p).then(
      (d) => { if (alive) setVin(d); },
      () => { if (alive) setVin({ runs: [], rule: '' }); },
    );
    return () => { alive = false; };
  }, [region, metric, targetDay, asOf]);

  if (err) return <div className="view"><ErrorBox error={err} /></div>;
  if (!series) return <Skeleton />;

  const { metric_info: info } = series;
  const unit = info.unit;
  const dates = [...new Set([...series.actual.map((a) => a.date), ...series.forecast.map((f) => f.date)])].sort();
  const actBy = Object.fromEntries(series.actual.map((a) => [a.date, a]));
  const fcBy = Object.fromEntries(series.forecast.map((f) => [f.date, f]));
  const curBy = Object.fromEntries((series.current || []).map((c) => [c.date, c]));
  const lastAct = [...series.actual].reverse().find((a) => a.value != null);
  const lastFc = [...series.forecast].reverse().find((f) => f.value != null);
  const diff = lastAct && lastFc && lastFc.date === lastAct.date ? lastFc.value - lastAct.value : null;
  const changed = asOf ? series.actual.filter((a) => curBy[a.date] && (curBy[a.date].value !== a.value || curBy[a.date].product !== a.product)) : [];
  const flagged = series.actual.filter((a) => a.flag && a.flag !== 'OK').length;
  const zero = info.agg === 'sum';
  const regionLabel = meta.regions.find((r) => r.region_id === region)?.name || region;

  const cols = [
    { label: 'Date', k: 'date' },
    { label: `Value (${unit})`, k: 'value', cls: 'num', fmt: (v) => fmt(v, 2) },
    ...(asOf ? [{ label: 'Now (today)', render: (r) => (curBy[r.date] ? `${fmt(curBy[r.date].value, 2)} (v${curBy[r.date].version_no ?? '—'})` : '—') }] : []),
    { label: 'Product', k: 'product' },
    { label: 'Known (UTC)', k: 'known_ts', fmt: (v) => tsShort(v) },
    { label: 'v', k: 'version_no', cls: 'num', fmt: (v) => (v == null ? '—' : `v${v}`) },
    { label: 'Hours', k: 'n_hours', cls: 'num' },
    { label: 'Quality', k: 'flag', render: (r) => <Flags value={r.flag} /> },
  ];

  return (
    <div className="view">
      <div className="card">
        <div className="toolbar" style={{ marginBottom: 0 }}>
          <div className="field">
            <label htmlFor="ex-region">Region</label>
            <select id="ex-region" value={region} onChange={(e) => setRegion(e.target.value)}>
              <RegionOptions meta={meta} />
            </select>
          </div>
          <div className="field">
            <label htmlFor="ex-metric">Metric</label>
            <select id="ex-metric" value={metric} onChange={(e) => setMetric(e.target.value)}>
              {meta.metrics.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
            </select>
          </div>
          <div className="field">
            <label htmlFor="ex-start">From</label>
            <input id="ex-start" type="date" value={start} min={meta.dates.data_lo} max={meta.dates.data_hi} onChange={(e) => setStart(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="ex-end">To</label>
            <input id="ex-end" type="date" value={end} min={meta.dates.data_lo} max={meta.dates.data_hi} onChange={(e) => setEnd(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="ex-asof">As-of replay</label>
            <select id="ex-asof" value={asOfSel} onChange={(e) => setAsOfSel(e.target.value)}>
              <option value="">Current (latest known)</option>
              {meta.as_of_presets.map((p) => <option key={p.key} value={p.value}>{p.label}</option>)}
              <option value="__custom">Custom UTC time…</option>
            </select>
          </div>
          {asOfSel === '__custom' && (
            <div className="field">
              <label htmlFor="ex-custom">Custom UTC time</label>
              <input id="ex-custom" type="datetime-local" value={custom} onChange={(e) => setCustom(e.target.value)} />
            </div>
          )}
        </div>
        {asOf && (
          <div className="mt">
            <Callout tone={series.actual.length === 0 ? 'warn' : 'pink'}>
              <b>As-of replay.</b> Only data known by {asOf} UTC is used.{' '}
              {series.actual.length === 0
                ? 'No reanalysis (ERA5) was known at this time: final ERA5 was published later, so only forecast values are shown.'
                : `${changed.length} of ${series.actual.length} observed daily values differ from what is known today${changed.length ? ` (${changed.map((c) => dateShort(c.date)).join(', ')})` : ''}.`}
            </Callout>
          </div>
        )}
        <div className="mt">
          <Callout>
            <b>{regionLabel}</b> · {info.label} · {start} → {end}. Hourly values are UTC; daily figures are IST civil days.
            The ERA5 acquisition window is trimmed to exact IST day boundaries, so all seven declared actual days have 24 valid hours; forecast runs still produce PARTIAL_DAY edge dates.
          </Callout>
        </div>
      </div>

      <div className="kpis gap-top">
        <Kpi k="Latest observed (ERA5)" v={<>{fmt(lastAct?.value, 2)}<small>{unit}</small></>} s={lastAct ? `${lastAct.date} · ${lastAct.product} · flag ${lastAct.flag}` : 'No value in range'} />
        <Kpi k="Latest forecast (IFS)" v={<>{fmt(lastFc?.value, 2)}<small>{unit}</small></>} s={lastFc ? `${lastFc.date} · run ${tsShort(lastFc.issue_ts)}Z · lead ${lastFc.lead_days} d` : 'No forecast in range'} />
        <Kpi k="Forecast − observed" v={<>{diff == null ? '—' : `${diff >= 0 ? '+' : ''}${fmt(diff, 2)}`}<small>{diff == null ? '' : unit}</small></>} s="Same day, latest forecast run vs ERA5" />
        <Kpi k="Observed rows" v={<>{series.actual.length}<small> days</small></>} s={`${flagged} carry a non-OK flag${asOf ? ` · ${changed.length} changed vs today` : ''}`} />
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div>
            <h3>Observed vs latest forecast — {regionLabel}</h3>
            <p className="card-sub">
              Solid line: {lastAct?.product || 'ERA5'} reanalysis. Dashed line: the latest-issued forecast run for each day. {info.label}.
            </p>
          </div>
          {lastFc && <span className="chip">last run <b>{tsShort(lastFc.issue_ts)}Z</b></span>}
        </div>
        <ChartFrame height={300}>
          {(w) => (
            <LineChart
              width={w}
              height={300}
              unit={unit}
              labels={dates.map(dateShort)}
              zero={zero}
              area
              series={[
                { name: 'Observed (ERA5)', color: 'var(--b)', values: dates.map((d) => actBy[d]?.value ?? null) },
                { name: 'Latest forecast (IFS)', color: 'var(--c)', dash: '6 4', area: false, values: dates.map((d) => fcBy[d]?.value ?? null) },
              ]}
              empty="No values in this range at this as-of time"
            />
          )}
        </ChartFrame>
        <Legend items={[{ name: 'Observed (ERA5)', color: 'var(--b)' }, { name: 'Latest forecast (IFS)', color: 'var(--c)', dash: true }]} />
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div>
            <h3>Hourly values — {regionLabel}</h3>
            <p className="card-sub">
              Hourly weather for every region, from the regional hourly series. Hours are UTC on one IST civil day
              (00:30–23:30 IST). Forecast: every run is kept; the default for each hour is the latest-issued run covering it.
            </p>
          </div>
          <div className="field">
            <label htmlFor="ex-hvar">Variable</label>
            <select id="ex-hvar" value={hVar} onChange={(e) => setHVar(e.target.value)}>
              {Object.entries(meta.variables || {}).map(([k, v]) => <option key={k} value={k}>{v.label} ({v.unit})</option>)}
            </select>
          </div>
          <div className="field">
            <label htmlFor="ex-hday">IST day</label>
            <input id="ex-hday" type="date" value={hDay} min={meta.dates.data_lo} max={meta.dates.data_hi} onChange={(e) => setHDay(e.target.value)} />
          </div>
        </div>
        {!hourly && <div className="skeleton" style={{ height: 120 }} />}
        {hourly && hourly.hours.length > 0 && (
          <>
            <ChartFrame height={260}>
              {(w) => (
                <LineChart
                  width={w}
                  height={260}
                  unit={hourly.unit}
                  labels={hourly.hours.map((h) => h.ist_time)}
                  series={[
                    { name: 'Observed (ERA5)', color: 'var(--b)', values: hourly.hours.map((h) => h.actual?.value ?? null) },
                    { name: 'Forecast (IFS)', color: 'var(--c)', dash: '6 4', area: false, values: hourly.hours.map((h) => h.forecast?.value ?? null) },
                  ]}
                  empty="No hourly values for this day"
                />
              )}
            </ChartFrame>
            <Legend items={[{ name: 'Observed (ERA5)', color: 'var(--b)' }, { name: 'Forecast (IFS)', color: 'var(--c)', dash: true }]} />
            <Table
              cols={[
                { label: 'IST', k: 'ist_time' },
                { label: 'UTC', k: 'valid_ts', fmt: (v) => String(v).slice(11, 16) },
                { label: `ERA5 (${hourly.unit})`, render: (r) => fmt(r.actual?.value, 2) },
                { label: 'Product', render: (r) => r.actual?.product || '—' },
                { label: `Default forecast (${hourly.unit})`, render: (r) => fmt(r.forecast?.value, 2) },
                { label: 'Run (UTC)', render: (r) => (r.forecast ? tsShort(r.forecast.issue_ts) : '—') },
                { label: 'Lead', render: (r) => (r.forecast ? `${r.forecast.lead_hours} h` : '—') },
                { label: 'Runs', k: 'forecast_runs', cls: 'num' },
                { label: 'Flag', render: (r) => (r.forecast ? <Flags value={r.forecast.flag} /> : '—') },
              ]}
              rows={hourly.hours}
              scroll
            />
            <div className="mt"><Callout>{hourly.rule}</Callout></div>
          </>
        )}
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div>
            <h3>Daily reanalysis rows with provenance</h3>
            <p className="card-sub">
              {asOf ? 'Values as they were known at the as-of time, next to the value known today. Changed rows are highlighted.' : 'One row per IST day: product, known time, version, valid hours and flag.'}
            </p>
          </div>
        </div>
        {series.actual.length === 0 ? (
          <Callout tone="warn">No reanalysis rows were known at this as-of time.</Callout>
        ) : (
          <Table
            cols={cols}
            rows={series.actual}
            scroll
            rowProps={(r) => ({ className: asOf && curBy[r.date] && (curBy[r.date].value !== r.value || curBy[r.date].product !== r.product) ? 'diff' : '' })}
          />
        )}
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div>
            <h3>Forecast vintages for one target day</h3>
            <p className="card-sub">Every forecast run that covers this day is kept. The displayed forecast is the most recently issued eligible run, not the most recently arrived one.</p>
          </div>
          <div className="field">
            <label htmlFor="ex-vdate">Target day</label>
            <input id="ex-vdate" type="date" value={targetDay} min={meta.dates.data_lo} max={addDays(meta.dates.data_hi, 5)} onChange={(e) => setTargetDay(e.target.value)} />
          </div>
        </div>
        {!vin && <div className="skeleton" style={{ height: 110 }} />}
        {vin && vin.runs.length > 0 && (
          <>
            <Table
              cols={[
                { label: 'Run (issue, UTC)', k: 'issue_ts', fmt: (v) => tsShort(v) },
                { label: 'Lead', k: 'lead_days', cls: 'num', fmt: (v) => `${v} d` },
                { label: `Value (${unit})`, k: 'value', cls: 'num', fmt: (v) => fmt(v, 2) },
                { label: 'Known (UTC)', k: 'known_ts', fmt: (v) => tsShort(v) },
                { label: 'Flag', k: 'flag', render: (r) => <Flags value={r.flag} /> },
                { label: '', k: 'latest', render: (r) => (r.latest ? <span className="badge-new">default forecast</span> : null) },
              ]}
              rows={vin.runs}
            />
            <div className="mt"><Callout>{vin.rule}</Callout></div>
          </>
        )}
        {vin && vin.runs.length === 0 && (
          <Callout tone="warn">
            No forecast covers {targetDay} for this region and metric{asOf ? ` as of ${asOf}` : ''}. Runs reach about 3 days
            ahead, and daily rows with fewer than 24 valid hours are excluded (PARTIAL_DAY).
          </Callout>
        )}
      </div>
    </div>
  );
}
