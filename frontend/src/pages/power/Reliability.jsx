import { useState } from 'react';
import { api, apiPost, fetchCached } from '../../api';
import { useLoad } from '../../hooks';
import { changeTone, fmt, srcLabel, titleCase, tsShort } from '../../format';
import { Callout, ErrorBox, Kpi, Skeleton, StepCard, Table } from '../../components';
import { LineageModal } from './Daily';

const ChangeType = ({ t }) => (
  <span className={`flag ${changeTone(t)}`} style={changeTone(t) ? undefined : { color: 'var(--muted)' }}>{t}</span>
);

const summarize = (o) => (o ? `met ${o.energy_met_mu ?? '—'} · shortage ${o.energy_shortage_mu ?? '—'} · ${srcLabel(o.source_type)}` : '—');

function PowerFacts({ step }) {
  const f = step.facts || {};
  if (step.key === 'first_run') {
    return (
      <div className="fact-grid">
        <div className="fact">
          <span className="fk">Missing state-days</span>
          {f.missing_dates && f.missing_dates.length
            ? f.missing_dates.map((d) => <span key={d} className="flag warn" style={{ marginRight: 5 }}>{d}</span>)
            : 'none'}
          <span className="small muted"> shown as MISSING in gold</span>
        </div>
        <div className="fact">
          <span className="fk">Quarantined files</span>
          {f.quarantined && f.quarantined.length
            ? f.quarantined.map((q, i) => <div key={i}><b>{q.file_name}</b><br /><span className="small muted">{q.error}</span></div>)
            : 'none'}
        </div>
        <div className="fact"><span className="fk">PDF fallback rows</span><b>{f.pdf_fallback_rows}</b> state-days served from the PDF (rounded to 0.1 MU)</div>
        <div className="fact good"><span className="fk">Isolation</span>Each file runs in its own transaction: one bad file never blocks the rest, and it is retried later.</div>
      </div>
    );
  }
  if (step.key === 'rerun' || step.key === 'rerun_after') {
    return (
      <div className="fact-grid">
        <div className={`fact ${f.fingerprint_unchanged ? 'good' : ''}`}>
          <span className="fk">Gold fingerprint</span>
          <span className="big">{f.fingerprint_unchanged ? '✓ unchanged' : 'changed'}</span>
        </div>
        {f.duplicate_keys !== undefined && <div className="fact"><span className="fk">Duplicate gold keys</span><span className="big">{f.duplicate_keys}</span></div>}
        {f.bronze_files !== undefined && <div className="fact"><span className="fk">Bronze files</span><span className="big">{f.bronze_files}</span></div>}
      </div>
    );
  }
  if (step.key === 'late_files') {
    return (
      <>
        <div className="section-label" style={{ marginTop: 12 }}>Late state-days (flagged LATE_ARRIVAL)</div>
        <Table
          cols={[
            { label: 'Data date', k: 'data_date' },
            { label: 'State', k: 'state_code' },
            { label: 'Met MU', k: 'energy_met_mu', cls: 'num', fmt: (v) => fmt(v, 2) },
            { label: 'Version', k: 'version_no', cls: 'num' },
            { label: 'Quality', k: 'quality_flag', render: (r) => <span className="flag warn">{r.quality_flag}</span> },
          ]}
          rows={f.late_rows || []}
          scroll
        />
        <div className="section-label" style={{ marginTop: 12 }}>Upgrades and late arrivals in the change log</div>
        <div className="rows-list">
          {(f.upgrades || []).map((u, i) => (
            <div className="row-item" key={i}>
              <span className="t">{u.data_date}</span>
              <b>{u.state_code}</b>
              <span className="small muted">{summarize(u.old)} → {summarize(u.new)}</span>
              <span className="grow small faint">{u.reason}</span>
            </div>
          ))}
        </div>
      </>
    );
  }
  if (step.key === 'correction') {
    const mh = f.maharashtra_18_nov || {};
    const tr = f.tripura_18_nov || {};
    return (
      <>
        <div className="fact-grid">
          <div className="fact">
            <span className="fk">Maharashtra · 18 Nov (after correction)</span>
            <span className="big">{fmt(mh.energy_met_mu, 2)} MU</span><br />
            <span className="small muted">energy met · shortage {fmt(mh.energy_shortage_mu, 2)} MU · v{mh.version_no} · {String(mh.quality_flag || '').split('|').join(' ')}</span>
          </div>
          <div className="fact">
            <span className="fk">Tripura · 18 Nov (after correction)</span>
            <span className="big">{fmt(tr.energy_met_mu, 2)} MU</span><br />
            <span className="small muted">energy met · shortage {fmt(tr.energy_shortage_mu, 2)} MU · v{tr.version_no} · {String(tr.quality_flag || '').split('|').join(' ')}</span>
          </div>
          <div className="fact"><span className="fk">Synthetic</span>The revised 18-Nov file is synthetic and labelled as such: no real revision occurred in this window.</div>
        </div>
        <div className="section-label" style={{ marginTop: 12 }}>Change log entries (old → new)</div>
        <div className="rows-list">
          {(f.changes || []).map((c, i) => (
            <div className="row-item" key={i}>
              <ChangeType t={c.change_type} />
              <b>{c.state_code} {c.data_date}</b>
              <span className="small muted">{summarize(c.old)} → {summarize(c.new)}</span>
            </div>
          ))}
        </div>
        <div className="section-label" style={{ marginTop: 12 }}>Lineage · Maharashtra 18 Nov (every silver candidate)</div>
        <Table
          cols={[
            { label: 'File', k: 'file_name', fmt: (v) => <span className="mono small">{v}</span> },
            { label: 'Type', k: 'report_type', fmt: (v) => srcLabel(v) },
            { label: 'Published', k: 'publish_ts', fmt: (v) => tsShort(v) },
            { label: 'Decimals', k: 'precision_dp', cls: 'num' },
            { label: 'Met MU', k: 'energy_met_mu', cls: 'num', fmt: (v) => fmt(v, 2) },
            { label: 'Shortage MU', k: 'energy_shortage_mu', cls: 'num', fmt: (v) => fmt(v, 2) },
          ]}
          rows={f.lineage_mh_18_nov || []}
        />
      </>
    );
  }
  return null;
}

export default function Reliability({ meta }) {
  const { loading, data, error } = useLoad(
    () => Promise.all([
      fetchCached('powerChanges', () => api('/api/power/changes')),
      fetchCached('powerQuality', () => api('/api/power/quality')),
      fetchCached('powerRuns', () => api('/api/power/runs')),
    ]),
    [],
  );
  const [filter, setFilter] = useState(null);
  const [lineage, setLineage] = useState(null);
  const [linState, setLinState] = useState('MH');
  const [linDate, setLinDate] = useState('2025-11-18');
  const [demo, setDemo] = useState({ running: false, data: null, error: null });

  if (loading) return <Skeleton />;
  if (error) return <div className="view"><ErrorBox error={error} /></div>;
  const [chg, qual, runs] = data;
  const types = Object.keys(chg.counts || {});
  const defaultFilter = types.some((t) => t !== 'INSERT') ? 'CHANGES' : 'ALL';
  const f = filter ?? defaultFilter;
  const shown = chg.changes.filter((c) => (f === 'ALL' ? true : f === 'CHANGES' ? c.change_type !== 'INSERT' : c.change_type === f));
  const last = runs.runs[0];
  const totalChanges = Object.values(chg.counts || {}).reduce((a, b) => a + b, 0);
  const filterOpts = [
    ['ALL', `All (${totalChanges})`],
    ...(types.some((t) => t !== 'INSERT') ? [['CHANGES', `Non-insert changes (${totalChanges - (chg.counts.INSERT || 0)})`]] : []),
    ...types.map((t) => [t, `${titleCase(t)} (${chg.counts[t]})`]),
  ];

  const runDemo = async () => {
    setDemo({ running: true, data: null, error: null });
    try {
      const d = await apiPost('/api/power/demo');
      setDemo({ running: false, data: d, error: null });
    } catch (e) {
      setDemo({ running: false, data: null, error: e.message });
    }
  };

  return (
    <div className="view">
      <div className="kpis">
        <Kpi k="Last pipeline run" v={<span style={{ fontSize: 19 }}>{last?.run_id || '—'}</span>} s={last ? `${tsShort(last.started_at)} → ${tsShort(last.finished_at)}` : ''} />
        <Kpi k="Files loaded · skipped · failed" v={<>{last?.files_new ?? 0}<small> new</small></>} s={`${last?.files_skipped ?? 0} skipped as unchanged · ${last?.files_failed ?? 0} failed`} />
        <Kpi k="Gold rows · fingerprint" v={<span style={{ fontSize: 19 }}>{runs.fingerprint}</span>} s={`${last?.gold_inserted ?? 0} inserted, ${last?.gold_updated ?? 0} updated in the last run`} />
        <Kpi k="Logged changes" v={<>{chg.counts.INSERT ?? 0}<small> inserts</small></>} s={`${totalChanges - (chg.counts.INSERT || 0)} late / correction / upgrade events`} />
        <Kpi k="Quarantined files" v={<>{meta.counts.files_failed}</>} s={`${meta.counts.files} files hashed in bronze`} />
      </div>

      <div className="card lab gap-top">
        <div className="lab-head">
          <div>
            <h3>Reliability lab · rerun, late files, quarantine and a correction</h3>
            <p className="card-sub">
              Runs five stages on a fresh temporary warehouse: first run with late files absent and one corrupt file, an
              idempotent rerun, late files arriving, a revised report superseding the original, and a final rerun. Your
              main warehouse is not touched.
            </p>
          </div>
          <button className="btn primary" type="button" onClick={runDemo} disabled={demo.running}>
            {demo.running ? <><span className="spin" /> Running on a fresh warehouse…</> : (demo.data ? 'Run again (cached)' : 'Run the reliability demo')}
          </button>
        </div>
        {demo.running && <div className="mt"><Callout>This takes about 15 seconds. It parses the 14 bundled source files into an isolated SQLite database…</Callout></div>}
        {demo.error && <div className="mt"><Callout tone="warn">{demo.error}</Callout></div>}
        {demo.data && (
          <>
            <div className="demo-steps">
              {demo.data.steps.map((s) => <StepCard key={s.step} step={s}><PowerFacts step={s} /></StepCard>)}
            </div>
            <div className="mt"><Callout>{demo.data.synthetic_note} {demo.data.runtime_note} Scope: {demo.data.scope}.</Callout></div>
          </>
        )}
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div className="h-left">
            <h3>Gold change log</h3>
            <p className="card-sub">Every insert, late arrival, source upgrade and correction with old and new values.</p>
          </div>
          <div className="seg" role="tablist" aria-label="Filter change log">
            {filterOpts.map(([k, label]) => (
              <button key={k} type="button" className={f === k ? 'on' : ''} onClick={() => setFilter(k)}>{label}</button>
            ))}
          </div>
        </div>
        {shown.length === 0 ? (
          <Callout tone="warn">No non-insert changes are recorded in the main warehouse. Run the reliability demo above to see late files and a correction appear here.</Callout>
        ) : (
          <Table
            cols={[
              { label: '#', k: 'change_id', cls: 'num' },
              { label: 'Run', k: 'run_id', fmt: (v) => <span className="mono small">{v}</span> },
              { label: 'State', k: 'state_code' },
              { label: 'Date', k: 'data_date' },
              { label: 'Type', k: 'change_type', render: (r) => <ChangeType t={r.change_type} /> },
              { label: 'Energy met MU', render: (r) => `${r.old?.energy_met_mu ?? '—'} → ${r.new?.energy_met_mu ?? '—'}` },
              { label: 'Shortage MU', render: (r) => `${r.old?.energy_shortage_mu ?? '—'} → ${r.new?.energy_shortage_mu ?? '—'}` },
              { label: 'Reason', k: 'reason', cls: 'wrap-cell' },
            ]}
            rows={shown}
            scroll
          />
        )}
      </div>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head"><div><h3>Data-quality results</h3><p className="card-sub">Window-level checks from the last run. Row-level checks live in the silver flags.</p></div></div>
          <Table
            cols={[
              { label: 'Severity', k: 'severity', render: (r) => <span className={`flag ${r.severity === 'ERROR' ? 'bad' : r.severity === 'WARN' ? 'warn' : ''}`}>{r.severity}</span> },
              { label: 'Check', k: 'check_name' },
              { label: 'State', k: 'state_code', fmt: (v) => v || '—' },
              { label: 'Date', k: 'data_date', fmt: (v) => v || '—' },
              { label: 'Detail', k: 'detail', cls: 'wrap-cell' },
            ]}
            rows={qual}
            scroll
          />
        </div>
        <div className="card">
          <div className="card-head"><div><h3>Pipeline runs</h3><p className="card-sub">Each run records counts and the gold fingerprint. Identical input gives an identical fingerprint.</p></div></div>
          <Table
            cols={[
              { label: 'Run', k: 'run_id', fmt: (v) => <span className="mono small">{v}</span> },
              { label: 'Started', k: 'started_at', fmt: (v) => tsShort(v) },
              { label: 'Seen', k: 'files_seen', cls: 'num' },
              { label: 'New', k: 'files_new', cls: 'num' },
              { label: 'Skipped', k: 'files_skipped', cls: 'num' },
              { label: 'Failed', k: 'files_failed', cls: 'num' },
              { label: 'Inserted', k: 'gold_inserted', cls: 'num' },
              { label: 'Updated', k: 'gold_updated', cls: 'num' },
            ]}
            rows={runs.runs}
            scroll
          />
          <div className="mt">
            <div className="section-label">Source-priority rule</div>
            <Callout>{meta.priority_rule}</Callout>
          </div>
        </div>
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div className="h-left">
            <h3>Lineage explorer</h3>
            <p className="card-sub">Pick any state-day to see every competing source record, the rank rule and the change history.</p>
          </div>
          <div className="toolbar" style={{ marginBottom: 0 }}>
            <div className="field">
              <label htmlFor="lin-state">State</label>
              <select id="lin-state" value={linState} onChange={(e) => setLinState(e.target.value)}>
                {meta.states.map((s) => <option key={s.state_code} value={s.state_code}>{s.state_name}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="lin-date">Data date</label>
              <select id="lin-date" value={linDate} onChange={(e) => setLinDate(e.target.value)}>
                {meta.dates.map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
            </div>
            <button className="btn" type="button" onClick={() => setLineage({ state: linState, date: linDate })}>Show lineage →</button>
          </div>
        </div>
        <Callout>Every state-day has an XLS and a PDF candidate. The XLS wins because it keeps 2 decimals; if an XLS revision is later published, the latest publication of the same type wins.</Callout>
      </div>

      {lineage && <LineageModal req={lineage} onClose={() => setLineage(null)} />}
    </div>
  );
}
