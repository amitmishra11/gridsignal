import { Callout, Chat, Flags, Table } from '../../components';
import { fmt, tsShort } from '../../format';

const SUGGESTED = [
  'Compare mean temperature across states for 7-13 Dec 2026',
  'Which district had the most rain for 7-13 Dec 2026?',
  'How accurate is the 2-day temperature forecast?',
  'Forecast for Gangtok on 13 Dec 2026',
  'What was the wind speed in Goa on 10 Dec 2026?',
  'What was the temperature in Panaji on 10 Dec 2026?',
];

const INTRO = `Ask about the weather gold tables in plain English. Examples:
· Compare mean temperature across states for 7-13 Dec 2026
· Which district had the most rain for 7-13 Dec 2026?
· Forecast for Gangtok on 13 Dec 2026
· How accurate is the 3-day temperature forecast?
· Point query at 15.4909, 73.8278 on 10 Dec 2026 06:00 UTC

The agent is deterministic and rule-based: it reads the curated tables only, shows the rows it used with their quality flags, adds a standing caveat, and never invents a value for a missing day.`;

function WeatherRows({ res }) {
  const rows = res.rows || [];
  if (!rows.length) return null;
  const unit = rows[0].unit || '';
  let cols;
  if (res.kind === 'verification') {
    cols = [
      { label: 'Lead', k: 'lead_days', cls: 'num', fmt: (v) => `${v} d` },
      { label: 'Pairs', k: 'n', cls: 'num' },
      { label: `Bias (${unit})`, k: 'bias', cls: 'num', fmt: (v) => `${v >= 0 ? '+' : ''}${fmt(v, 2)}` },
      { label: `MAE (${unit})`, k: 'mae', cls: 'num', fmt: (v) => fmt(v, 2) },
      { label: `RMSE (${unit})`, k: 'rmse', cls: 'num', fmt: (v) => fmt(v, 2) },
    ];
  } else if (res.kind === 'ranking') {
    cols = [
      { label: 'Region', k: 'region' },
      { label: 'Metric', k: 'metric', fmt: (v) => String(v || '').replace(/_/g, ' ') },
      { label: 'How', k: 'how' },
      { label: `Value (${unit})`, k: 'value', cls: 'num', fmt: (v) => fmt(v, 2) },
      { label: 'Days', k: 'n_days', cls: 'num' },
      { label: 'Period', render: (r) => `${r.date_from || ''} → ${r.date_to || ''}` },
    ];
  } else if (res.kind === 'point') {
    cols = [
      { label: 'Valid (UTC)', k: 'valid_ts', fmt: (v) => tsShort(v) },
      { label: 'Variable', k: 'variable', fmt: (v) => String(v || '').replace(/_/g, ' ') },
      { label: `Value (${unit})`, k: 'value', cls: 'num', fmt: (v) => fmt(v, 2) },
      { label: 'Product', k: 'product' },
      { label: 'Near region', k: 'region' },
      { label: 'Run (UTC)', k: 'issue_ts', fmt: (v) => (v ? tsShort(v) : '—') },
    ];
  } else if (res.kind === 'forecast') {
    cols = [
      { label: 'Region', k: 'region' },
      { label: 'Date', k: 'date' },
      { label: 'Run (UTC)', k: 'issue_ts', fmt: (v) => tsShort(v) },
      { label: 'Lead', k: 'lead_days', cls: 'num', fmt: (v) => `${v} d` },
      { label: `Value (${unit})`, k: 'value', cls: 'num', fmt: (v) => fmt(v, 2) },
      { label: 'Flag', k: 'flag', render: (r) => <Flags value={r.flag} /> },
    ];
  } else {
    cols = [
      { label: 'Region', k: 'region' },
      { label: 'Date', k: 'date' },
      { label: 'Metric', k: 'metric', fmt: (v) => String(v || '').replace(/_/g, ' ') },
      { label: `Value (${unit})`, k: 'value', cls: 'num', fmt: (v) => fmt(v, 2) },
      { label: 'Product', k: 'product' },
      { label: 'Known (UTC)', k: 'known_ts', fmt: (v) => tsShort(v) },
      { label: 'v', k: 'version_no', cls: 'num', fmt: (v) => (v == null ? '—' : `v${v}`) },
      { label: 'Flag', k: 'flag', render: (r) => <Flags value={r.flag} /> },
    ];
  }
  return (
    <div className="sub-block">
      <div className="section-label">Rows used ({rows.length})</div>
      <Table scroll={rows.length > 6} cols={cols} rows={rows} />
    </div>
  );
}

export function AgentTab() {
  return (
    <div className="view">
      <div className="g2">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Ask the weather tables</h3>
              <p className="card-sub">Rule-based and deterministic: no LLM, no API key. Every answer lists the rows used and their quality flags.</p>
            </div>
            <span className="chip">GET /api/weather/ask?q=…</span>
          </div>
          <Chat endpoint="/api/weather/ask" suggestions={SUGGESTED} intro={INTRO} renderRows={(res) => <WeatherRows res={res} />} />
        </div>
        <div className="card">
          <h3>What the agent can answer</h3>
          <ul className="clean mt">
            <li><b>Daily values and ranges:</b> a region or district, a metric and a date (&quot;temperature in Goa on 10 Dec 2026&quot;) or a date range.</li>
            <li><b>Rankings:</b> which state or district had the highest or lowest average, total or peak.</li>
            <li><b>Forecasts:</b> the default forecast for a region and day, with its run, lead time and flag.</li>
            <li><b>As-of replay:</b> what was known at a given time, using the known time of each row.</li>
            <li><b>Forecast skill:</b> &quot;How accurate is the 2-day temperature forecast?&quot; returns bias, MAE and RMSE by lead.</li>
            <li><b>Point queries:</b> a latitude and longitude with a variable and an hour, interpolated from the four surrounding grid nodes.</li>
          </ul>
          <div className="mt">
            <Callout>
              <b>Standing caveat shown on every answer.</b> Values are area-weighted means on a 0.25° (~25 km) grid. ERA5 is a
              reanalysis, not station data. Forecast error is measured against ERA5, not ground truth. Daily figures use
              IST days; hourly values are UTC.
            </Callout>
          </div>
          <div className="mt">
            <Callout tone="pink">
              <b>Sikkim caveat.</b> Sikkim is hilly and the grid is coarse there. Answers about Sikkim add an explicit
              caution to the text.
            </Callout>
          </div>
          <div className="mt">
            <Callout tone="warn">
              <b>Swap in an LLM if you want.</b> The parser is deliberately small and testable. An LLM tool call can use
              the same <span className="mono small">respond()</span> function as its tool and get the same structured
              rows, flags and caveats back.
            </Callout>
          </div>
        </div>
      </div>
    </div>
  );
}
