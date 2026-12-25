import { api, fetchCached } from '../api';
import { useLoad } from '../hooks';
import { fmt, nf } from '../format';
import { ErrorBox, Kpi, Skeleton } from '../components';

const ARCH = [
  ['01 · Bronze', 'Raw + metadata', 'Original files and API payloads, keyed by SHA-256, with request URL, model, issue and fetch time.'],
  ['02 · Silver', 'Parsed + validated', 'Typed rows per file: state-name normalisation, unit and range checks, date integrity, every version kept.'],
  ['03 · Gold', 'One winning row', 'Deterministic source-priority rule; version number, quality flags, change log and lineage on every row.'],
  ['04 · API', 'FastAPI', 'REST endpoints for series, analytics, lineage, quality, as-of replay, point queries and the Q&A agent. Swagger at /docs.'],
  ['05 · App', 'React + Vite', 'This dashboard: responsive charts drawn as SVG, map, reliability lab and chat. No chart CDN needed.'],
];

const FEATURES = [
  ['Safe reruns', 'Files are keyed by SHA-256 and gold is rebuilt deterministically. A second run produces the same fingerprint and zero duplicate keys.'],
  ['Late arrivals', 'A file or forecast run that arrives late is kept and flagged. It never displaces newer information; as-of replay still shows what was known then.'],
  ['Corrections', 'A revised report or final reanalysis replaces the preliminary value, bumps the version and logs old and new values. Nothing is erased.'],
  ['Quality gates', 'Missing values, negative energy, unit changes, grid mismatches and implausible load factors are flagged, rejected or quarantined per file.'],
  ['Provenance everywhere', 'Each row carries its source file, publication time, precision, version and flag index: brown, silver or gold.'],
  ['Deterministic Q&A', 'The agent reads only the gold layer, shows the rows it used with their flags, and states its caveats. No LLM or API key is needed.'],
];

export default function Overview() {
  const { loading, data: ov, error } = useLoad(() => fetchCached('overview', () => api('/api/overview')), []);
  if (loading) return <Skeleton />;
  if (error) return <div className="view"><ErrorBox error={error} /></div>;
  const p = ov.power;
  const w = ov.weather;

  return (
    <div className="view">
      <section className="hero">
        <div className="eyebrow"><span className="dot" /> Two reliability-first data products · one API</div>
        <h1>
          Power and weather data you can <span className="grad">trace and trust</span>.
        </h1>
        <p className="lead">
          GridSignal turns official Indian grid reports and gridded weather data into versioned, quality-flagged data for
          states, districts and any point — with a live REST API, this dashboard, and a rule-based Q&amp;A agent that
          always states its caveats.
        </p>
        <div className="hero-cta">
          <a className="btn primary" href="#/power/daily">Explore GridPulse <span>→</span></a>
          <a className="btn primary" href="#/weather/explore" style={{ background: 'linear-gradient(120deg,#22d3ee,#818cf8)' }}>Explore SkyGrid <span>→</span></a>
          <a className="btn ghost" href="/docs" target="_blank" rel="noopener">API docs ↗</a>
        </div>
        <div className="kpis">
          <Kpi k="Power · gold state-days" v={<>{p.gold_rows}<small>/ {p.expected_rows}</small></>} s={`${p.states.length} states · ${p.window.start} → ${p.window.end}`} />
          <Kpi k="Weather · regions" v={w.regions} s={`${w.states.length} states + ${w.districts} districts on a 0.25° grid`} />
          <Kpi k="Forecast runs kept" v={w.forecast_runs} s={`${nf(w.forecast_rows, 0)} forecast rows · ${nf(w.actual_rows, 0)} reanalysis rows`} />
          <Kpi k="Temperature skill" v={<>{fmt(w.temp_mae_lead1, 2)}<small>°C</small></>} s="MAE at lead 1 day, forecast vs ERA5 (state areas)" />
        </div>
      </section>

      <section className="section">
        <div className="g2">
          <article className="card prod-card" style={{ '--accent': 'var(--a)' }}>
            <div className="prod-top">
              <span className="prod-ico" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M13 2 4 14h6l-1 8 9-12h-6l1-8z" /></svg>
              </span>
              <div>
                <span className="kind">GridPulse · Power</span>
                <h3>State power, day by day</h3>
              </div>
            </div>
            <p>
              Daily electricity required, supplied and shortfall for five states from Grid-India&apos;s official PSP reports
              (XLS primary, PDF fallback), with late-file, correction and PDF-upgrade handling.
            </p>
            <div className="prod-stats">
              <div className="prod-stat"><b>{p.gold_rows}</b><span>gold state-days ({p.expected_rows} expected)</span></div>
              <div className="prod-stat"><b>{nf(p.total_energy_met_mu, 0)} MU</b><span>energy met in the week</span></div>
              <div className="prod-stat"><b>{p.files}</b><span>source files hashed in bronze</span></div>
              <div className="prod-stat"><b>{nf(p.peak_demand_mw, 0)} MW</b><span>highest peak demand met</span></div>
            </div>
            <a className="link-arrow" href="#/power/daily">Open GridPulse workspace →</a>
          </article>

          <article className="card prod-card" style={{ '--accent': 'var(--b)' }}>
            <div className="prod-top">
              <span className="prod-ico" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="8" cy="8" r="3" /><path d="M8 2v1.5M2.5 8H4M4 4l1 1M12 4l-1 1" /><path d="M7 19h10a3.5 3.5 0 0 0 .4-7 5 5 0 0 0-9.6-1.2A4 4 0 0 0 7 19z" /></svg>
              </span>
              <div>
                <span className="kind">SkyGrid · Weather</span>
                <h3>Weather for every district and any point</h3>
              </div>
            </div>
            <p>
              Hourly weather for four states, {w.districts} districts and any point, from ERA5 reanalysis and ten ECMWF IFS
              runs. Every forecast vintage is kept; as-of replay shows what was known at the time.
            </p>
            <div className="prod-stats">
              <div className="prod-stat"><b>{w.regions}</b><span>regions ({w.states.length} states + {w.districts} districts)</span></div>
              <div className="prod-stat"><b>{fmt(w.temp_mae_lead1, 2)} °C</b><span>forecast MAE at lead 1 day vs ERA5</span></div>
              <div className="prod-stat"><b>{w.forecast_runs}</b><span>00Z forecast runs (4–13 Dec)</span></div>
              <div className="prod-stat"><b>{w.variables}</b><span>weather variables, {w.window.days} IST days</span></div>
            </div>
            <a className="link-arrow" href="#/weather/explore">Open SkyGrid workspace →</a>
          </article>
        </div>
      </section>

      <section className="section">
        <h2>Two products, one reliability layer</h2>
        <p className="sub">
          Raw files are kept untouched. Every derived number carries its source, version and quality flag. Reruns are safe;
          late and corrected data are handled by explicit, documented rules.
        </p>
        <div className="arch">
          {ARCH.map(([n, b, s]) => (
            <div className="arch-step" key={n}>
              <span className="n">{n}</span>
              <b>{b}</b>
              <span>{s}</span>
            </div>
          ))}
        </div>
        <div className="g3 gap-top">
          {FEATURES.map(([t, d]) => (
            <div className="card" key={t}>
              <h3>{t}</h3>
              <p className="card-sub" style={{ marginTop: 8 }}>{d}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="section">
        <div className="g2">
          <div className="card">
            <h3>Run the whole thing locally</h3>
            <p className="card-sub">Python builds both warehouses from the bundled samples on the first start. Node is only needed to rebuild the frontend.</p>
            <pre className="code"><span className="c"># Python 3.11+ · from the repo root</span>{'\n'}pip install -r requirements.txt{'\n'}python -m app            <span className="c"># builds warehouses, serves http://127.0.0.1:8000</span>{'\n'}<span className="c"># API docs: http://127.0.0.1:8000/docs</span>{'\n\n'}<span className="c"># rebuild the React dashboard (optional)</span>{'\n'}cd frontend && npm install && npm run build{'\n\n'}<span className="c"># product CLIs and tests</span>{'\n'}cd gridpulse && PYTHONPATH=src python -m psp demo{'\n'}cd skygrid && PYTHONPATH=src python -m wx demo</pre>
          </div>
          <div className="card">
            <h3>Scope of the bundled samples</h3>
            <ul className="clean mt">
              <li><b>GridPulse:</b> 5 states (Gujarat, Maharashtra, Karnataka, Goa, Tripura) × 7 days (17–23 Nov 2025), 14 real Grid-India files (7 XLS + 7 PDF).</li>
              <li><b>SkyGrid:</b> 4 states, {w.districts} districts, 7 IST days (7–13 Dec 2026), {w.forecast_runs} IFS 00Z runs (4–13 Dec), 7 variables; boundary snapshot geoBoundaries gbOpen ADM1 (CC BY 2.5 IN) + ADM2 (ODbL 1.0), version in the regions file.</li>
              <li><b>Reproducible demos:</b> each product&apos;s Reliability lab runs rerun, late-arrival and correction scenarios on a fresh temporary warehouse.</li>
              <li><b>Honest labels:</b> the power 18-Nov correction and the weather preliminary ERA5 snapshot are synthetic and marked as such; first/last IST days of the weather window are PARTIAL_DAY.</li>
            </ul>
          </div>
        </div>
      </section>
    </div>
  );
}
