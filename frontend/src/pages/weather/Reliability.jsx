import { useState } from 'react';
import { api, apiPost, fetchCached } from '../../api';
import { useLoad } from '../../hooks';
import { changeTone, fmt, int, titleCase, tsShort } from '../../format';
import { Callout, ErrorBox, Flags, Kpi, Skeleton, StepCard, Table } from '../../components';

const ChangeType = ({ t }) => (
  <span className={`flag ${changeTone(t)}`} style={changeTone(t) ? undefined : { color: 'var(--muted)' }}>{t}</span>
);

const sc = (t) => (t >= 0 ? '+' : '') + fmt(t, 2);

function WeatherFacts({ step }) {
  const f = step.facts || {};
  if (step.key === 'first_run') {
    const fc = f.forecast_tr_14_dec;
    return (
      <>
        <div className="fact-grid">
          <div className="fact">
            <span className="fk">Quarantined files</span>
            {f.quarantined && f.quarantined.length
              ? f.quarantined.map((q, i) => <div key={i}><b>{q.file_name}</b><br /><span className="small muted">{q.error}</span></div>)
              : 'none'}
          </div>
          <div className="fact">
            <span className="fk">Tripura temperature, 14 Dec forecast</span>
            {fc ? (
              <><span className="big">{fmt(fc.value, 2)} °C</span><br /><span className="small muted">run {tsShort(fc.issue_ts)}Z · lead {fc.lead_days} d</span></>
            ) : 'no eligible run'}
          </div>
          <div className="fact good">
            <span className="fk">Isolation</span>
            One corrupt run file is quarantined and retried later. Other files are loaded in the same run.
          </div>
        </div>
        <div className="section-label" style={{ marginTop: 12 }}>Tripura daily temperature rows (synthetic preliminary ERA5 fixture)</div>
        <Table
          cols={[
            { label: 'Date', k: 'date' },
            { label: 'Mean °C', k: 'value', cls: 'num', fmt: (v) => fmt(v, 2) },
            { label: 'Product', k: 'product' },
            { label: 'v', k: 'version_no', cls: 'num', fmt: (v) => (v == null ? '—' : `v${v}`) },
            { label: 'Quality', k: 'flag', render: (r) => <Flags value={r.flag} /> },
          ]}
          rows={f.tr_temperature || []}
        />
      </>
    );
  }
  if (step.key === 'rerun' || step.key === 'rerun_after') {
    return (
      <div className="fact-grid">
        <div className={`fact ${f.fingerprint_unchanged ? 'good' : ''}`}>
          <span className="fk">Gold fingerprint</span>
          <span className="big">{f.fingerprint_unchanged ? '✓ unchanged' : 'changed'}</span>
        </div>
        {f.duplicate_actual_keys !== undefined && (
          <div className="fact"><span className="fk">Duplicate actual keys</span><span className="big">{f.duplicate_actual_keys}</span></div>
        )}
        {f.duplicate_forecast_keys !== undefined && (
          <div className="fact"><span className="fk">Duplicate forecast keys</span><span className="big">{f.duplicate_forecast_keys}</span></div>
        )}
      </div>
    );
  }
  if (step.key === 'late_run') {
    const fc = f.latest_forecast_tr_14_dec;
    return (
      <div className="fact-grid">
        <div className="fact">
          <span className="fk">Late forecast rows (12-12 run)</span>
          <span className="big">{f.late_rows ?? '—'}</span><br />
          <span className="small muted">flagged LATE_ARRIVAL, kept as their own vintage</span>
        </div>
        <div className="fact">
          <span className="fk">Default forecast, Tripura 14 Dec</span>
          {fc ? (
            <><span className="big">{fmt(fc.value, 2)} °C</span><br /><span className="small muted">still run {tsShort(fc.issue_ts)}Z (lead {fc.lead_days} d) · the late run does not displace it</span></>
          ) : '—'}
        </div>
        <div className="fact">
          <span className="fk">As-of 12-12 12:00 UTC</span>
          <span className="big" style={{ fontSize: 16 }}>{f.as_of_2026_12_12_best_run_tr_14_dec ? `run ${tsShort(f.as_of_2026_12_12_best_run_tr_14_dec)}Z` : '—'}</span><br />
          <span className="small muted">only runs known by then are visible</span>
        </div>
      </div>
    );
  }
  if (step.key === 'correction') {
    const a = f.tr_10_dec_after || {};
    return (
      <>
        <div className="fact-grid">
          <div className="fact">
            <span className="fk">Tripura 10 Dec · before (synthetic fixture)</span>
            <span className="big">{fmt(f.tr_10_dec_before, 2)} °C</span>
          </div>
          <div className="fact good">
            <span className="fk">Tripura 10 Dec · after (final ERA5)</span>
            <span className="big">{fmt(a.value, 2)} °C</span><br />
            <span className="small muted">v{a.version_no} · {String(a.flag || '').split('|').join(' ')} · {a.product}</span>
          </div>
          <div className="fact">
            <span className="fk">As-of 15 Dec 00:00 UTC</span>
            <span className="big">{fmt(f.as_of_2026_12_15_value, 2)} °C</span><br />
            <span className="small muted">the as-of view still returns the synthetic fixture value</span>
          </div>
        </div>
        <div className="section-label" style={{ marginTop: 12 }}>Correction log entries (Tripura 10 Dec)</div>
        <div className="rows-list">
          {(f.corrections || []).map((c, i) => (
            <div className="row-item" key={i}>
              <ChangeType t="CORRECTION" />
              <b>{c.metric}</b>
              <span className="small muted">{fmt(c.old, 2)} → {fmt(c.new, 2)}</span>
            </div>
          ))}
        </div>
      </>
    );
  }
  return null;
}

export default function Reliability({ meta }) {
  const { loading, data, error } = useLoad(
    () => Promise.all([
      fetchCached('weatherChanges', () => api('/api/weather/changes')),
      fetchCached('weatherQuality', () => api('/api/weather/quality')),
      fetchCached('weatherRuns', () => api('/api/weather/runs')),
      fetchCached('weatherSources', () => api('/api/weather/sources')),
    ]),
    [],
  );
  const [filter, setFilter] = useState(null);
  const [demo, setDemo] = useState({ running: false, data: null, error: null });

  if (loading) return <Skeleton />;
  if (error) return <div className="view"><ErrorBox error={error} /></div>;
  const [chg, qual, runs, src] = data;
  const types = Object.keys(chg.counts || {});
  const defaultFilter = types.some((t) => t !== 'INSERT') ? 'CHANGES' : 'ALL';
  const f = filter ?? defaultFilter;
  const shown = chg.changes.filter((c) => (f === 'ALL' ? true : f === 'CHANGES' ? c.change_type !== 'INSERT' : c.change_type === f));
  const lastRun = runs.runs[0];
  const totalChanges = Object.values(chg.counts || {}).reduce((a, b) => a + b, 0);
  const filterOpts = [
    ['ALL', `All (${totalChanges})`],
    ...(types.some((t) => t !== 'INSERT') ? [['CHANGES', `Non-insert changes (${totalChanges - (chg.counts.INSERT || 0)})`]] : []),
    ...types.map((t) => [t, `${titleCase(t)} (${chg.counts[t]})`]),
  ];
  const failedQ = qual.filter((q) => q.status === 'FAIL').length;
  const warnQ = qual.filter((q) => q.status === 'WARN').length;

  const runDemo = async () => {
    setDemo({ running: true, data: null, error: null });
    try {
      const d = await apiPost('/api/weather/demo');
      setDemo({ running: false, data: d, error: null });
    } catch (e) {
      setDemo({ running: false, data: null, error: e.message });
    }
  };

  return (
    <div className="view">
      <div className="kpis">
        <Kpi k="Last pipeline run" v={<span style={{ fontSize: 19 }}>{lastRun?.run_id || '—'}</span>} s={lastRun ? tsShort(lastRun.started_at) : ''} />
        <Kpi k="Gold fingerprint" v={<span style={{ fontSize: 19 }}>{runs.fingerprint}</span>} s={`${meta.counts.actual_rows} actual rows · ${int(meta.counts.forecast_rows)} forecast rows`} />
        <Kpi k="Forecast runs · late rows" v={<>{meta.counts.runs}<small> runs</small></>} s={`${int(meta.counts.late_rows)} forecast rows flagged LATE_ARRIVAL`} />
        <Kpi k="Corrections logged" v={<>{meta.counts.corrections}</>} s={`${meta.counts.files} bronze files · ${meta.counts.files_failed} quarantined`} />
        <Kpi k="Quality checks" v={<>{qual.length}<small> results</small></>} s={`${failedQ} failed · ${warnQ} warnings in the last run`} />
      </div>

      <div className="card lab gap-top">
        <div className="lab-head">
          <div>
            <h3>Reliability lab · rerun, late run, synthetic preliminary-to-final correction and quarantined file</h3>
            <p className="card-sub">
              Runs five stages on a fresh temporary warehouse: a first delivery with a missing run, a synthetic preliminary
              ERA5 test fixture and one corrupt file; an idempotent rerun; the missing run arriving late; final ERA5 replacing
              the synthetic preliminary fixture; and a final rerun. Your main warehouse is not touched.
            </p>
          </div>
          <button className="btn primary" type="button" onClick={runDemo} disabled={demo.running}>
            {demo.running ? <><span className="spin" /> Running on a fresh warehouse…</> : (demo.data ? 'Run again (cached)' : 'Run the reliability demo')}
          </button>
        </div>
        <div className="mt"><Callout tone="warn"><b>Synthetic test fixture — not real preliminary ERA5 processing.</b> The preliminary snapshot is generated by perturbing the final ERA5 file (+0.8 °C, rain ×1.3, wind ×1.05) to test correction handling. It does not show a captured preliminary-to-final ERA5 publication.</Callout></div>
        {demo.running && <div className="mt"><Callout>The first run takes about 4 minutes: it ingests the 11 bundled sample files into an isolated SQLite database and computes grid weights. Later runs return the cached result in a few seconds.</Callout></div>}
        {demo.error && <div className="mt"><Callout tone="warn">{demo.error}</Callout></div>}
        {demo.data && (
          <>
            <div className="demo-steps">
              {demo.data.steps.map((s) => <StepCard key={s.step} step={s}><WeatherFacts step={s} /></StepCard>)}
            </div>
            <div className="mt"><Callout>{demo.data.synthetic_note} {demo.data.runtime_note} Scope: {demo.data.scope}.</Callout></div>
          </>
        )}
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div className="h-left">
            <h3>Gold change log</h3>
            <p className="card-sub">Every insert, correction, late arrival and refresh, with old and new values.</p>
          </div>
          <div className="seg" role="tablist" aria-label="Filter change log">
            {filterOpts.map(([k, label]) => (
              <button key={k} type="button" className={f === k ? 'on' : ''} onClick={() => setFilter(k)}>{label}</button>
            ))}
          </div>
        </div>
        {shown.length === 0 ? (
          <Callout tone="warn">No changes are recorded in the main warehouse for this filter. Run the reliability demo above to see late runs and a preliminary-to-final correction appear here.</Callout>
        ) : (
          <Table
            scroll
            cols={[
              { label: '#', k: 'change_id', cls: 'num' },
              { label: 'Table', k: 'tbl' },
              { label: 'Scope', render: (r) => <span className="mono small">{r.region_id}{r.issue_ts ? ` · run ${tsShort(r.issue_ts)}` : ''}</span> },
              { label: 'Date', k: 'date', fmt: (v) => v || '—' },
              { label: 'Metric', k: 'metric', fmt: (v) => <span className="small">{v || '—'}</span> },
              { label: 'Type', k: 'change_type', render: (r) => <ChangeType t={r.change_type} /> },
              { label: 'Old → new', render: (r) => `${fmt(r.old_value, 2)} → ${fmt(r.new_value, 2)}` },
              { label: 'Reason', k: 'reason', cls: 'wrap-cell' },
            ]}
            rows={shown}
          />
        )}
      </div>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Data-quality results ({qual.length})</h3>
              <p className="card-sub">Checks from the last run, failures first. Row-level checks live in the gold flags.</p>
            </div>
          </div>
          <Table
            scroll
            cols={[
              { label: 'Status', k: 'status', render: (r) => <span className={`flag ${r.status === 'FAIL' ? 'bad' : r.status === 'WARN' ? 'warn' : 'ok'}`}>{r.status}</span> },
              { label: 'Check', k: 'check_name' },
              { label: 'File', k: 'file_name', fmt: (v) => <span className="mono small">{v || '—'}</span> },
              { label: 'Detail', k: 'detail', cls: 'wrap-cell' },
            ]}
            rows={qual}
          />
        </div>
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Pipeline runs</h3>
              <p className="card-sub">Each run records counts and the gold fingerprint. Identical input gives an identical fingerprint.</p>
            </div>
          </div>
          <Table
            scroll
            cols={[
              { label: 'Run', k: 'run_id', fmt: (v) => <span className="mono small">{v}</span> },
              { label: 'Started', k: 'started_at', fmt: (v) => tsShort(v) },
              {
                label: 'Summary',
                render: (r) => (
                  <span className="small muted">
                    {Object.entries(r.summary || {}).filter(([k]) => !/^(run_id|fingerprint)$/.test(k)).map(([k, v]) => `${k}=${v}`).join(' · ')}
                  </span>
                ),
              },
            ]}
            rows={runs.runs}
          />
          <div className="mt">
            <div className="section-label">Version and priority rule</div>
            <div className="rows-list">
              {Object.entries(meta.products).map(([k, v]) => (
                <div className="row-item" key={k}>
                  <b className="mono small">{k}</b>
                  <span className="chip">{v.kind}</span>
                  <span className="chip">tier {v.tier}</span>
                  <span className="grow small muted">
                    {v.kind === 'actual'
                      ? 'higher tier replaces lower tier; a later known time wins within a tier'
                      : 'each run is its own vintage; later known time replaces a re-delivery of the same run'}
                  </span>
                </div>
              ))}
            </div>
            <div className="mt"><Callout>Actual rows: product tier first, then latest known time. Forecast: every run is kept; the default for a target day is the most recently issued eligible run, never the most recently arrived one. Daily rows need 24 valid hours; otherwise PARTIAL_DAY.</Callout></div>
          </div>
        </div>
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div>
            <h3>Bronze files ({src.files.length})</h3>
            <p className="card-sub">Every raw response is kept, keyed by SHA-256, with model, issue time, known time and fetch time. Re-ingesting the same bytes is a no-op.</p>
          </div>
          <span className="chip">sha256 keyed</span>
        </div>
        <Table
          scroll
          cols={[
            { label: 'File', k: 'file_name', fmt: (v) => <span className="mono small">{v}</span> },
            { label: 'Product', k: 'product' },
            { label: 'Issue (UTC)', k: 'issue_ts', fmt: (v) => (v ? tsShort(v) : '—') },
            { label: 'Known (UTC)', k: 'known_ts', fmt: (v) => tsShort(v) },
            { label: 'Fetched (UTC)', k: 'fetch_ts', fmt: (v) => tsShort(v) },
            { label: 'Size', k: 'size_bytes', cls: 'num', fmt: (v) => `${int(Math.round(v / 1024))} KB` },
            {
              label: 'Status', k: 'status',
              render: (r) => (r.status === 'PARSED' ? <span className="flag ok">PARSED</span> : <span className="flag bad" title={r.error || ''}>{r.status}</span>),
            },
            { label: 'SHA-256', k: 'sha256_short', fmt: (v) => <span className="mono small" title={v}>{v}</span> },
          ]}
          rows={src.files}
        />
        <div className="mt"><Callout tone="warn">{src.notes[0]}</Callout></div>
      </div>
    </div>
  );
}
