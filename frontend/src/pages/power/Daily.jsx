import { useState } from 'react';
import { api, fetchCached } from '../../api';
import { useLoad } from '../../hooks';
import { dateShort, fmt, nf, POWER_LABELS, srcLabel, tsShort } from '../../format';
import { Callout, ErrorBox, Flags, Kpi, Mini, Modal, Skeleton, Table } from '../../components';
import { BarChart, ChartFrame, Legend, LineChart } from '../../charts';

export function LineageModal({ req, onClose }) {
  const { loading, data, error } = useLoad(
    () => api('/api/power/lineage', { state: req.state, date: req.date }),
    [req.state, req.date],
  );
  return (
    <Modal onClose={onClose}>
      {loading && <div className="skeleton-wrap" style={{ padding: 0 }}><div className="skeleton short" /></div>}
      {error && <ErrorBox error={error} />}
      {data && (
        <>
          <h3>Lineage · {data.state_name} · {data.date}</h3>
          <p className="muted small">Every source record for this state-day, ranked by the deterministic source-priority rule.</p>
          <div className="mt"><Callout><b>Rule.</b> {data.rule}</Callout></div>
          {data.gold && (
            <div className="mini-kpis mt">
              <Mini k="Energy required (MU)" v={fmt(data.gold.energy_required_mu, 2)} />
              <Mini k="Energy met (MU)" v={fmt(data.gold.energy_met_mu, 2)} />
              <Mini k="Energy shortage (MU)" v={fmt(data.gold.energy_shortage_mu, 2)} />
              <Mini k="Version" v={`v${data.gold.version_no}`} s={`source ${srcLabel(data.gold.source_type)}`} />
              <Mini k="Quality" v={<Flags value={data.gold.quality_flag} />} s={data.gold.quality_notes || ''} />
            </div>
          )}
          <div className="section-label" style={{ marginTop: 16 }}>Competing silver records ({data.candidates.length})</div>
          <Table
            cols={[
              { label: '#', k: 'rank', cls: 'num' },
              { label: 'File', k: 'file_name', fmt: (v) => <span className="mono small">{v}</span> },
              { label: 'Type', k: 'report_type', fmt: (v) => srcLabel(v) },
              { label: 'Published', k: 'publish_ts', fmt: (v) => tsShort(v) },
              { label: 'Decimals', k: 'precision_dp', cls: 'num' },
              { label: 'Met MU', k: 'energy_met_mu', cls: 'num', fmt: (v) => fmt(v, 2) },
              { label: 'Shortage MU', k: 'energy_shortage_mu', cls: 'num', fmt: (v) => fmt(v, 2) },
              {
                label: 'Status', k: 'status',
                render: (r) => (r.selected
                  ? <span className="flag ok">selected</span>
                  : r.status === 'invalid' ? <span className="flag bad">invalid</span> : <span className="flag">superseded</span>),
              },
              { label: 'DQ flags', k: 'flags', fmt: (v) => ((v && v.length) ? v.join(', ') : '—') },
            ]}
            rows={data.candidates}
            rowProps={(r) => ({ className: r.selected ? 'sel' : (r.status === 'invalid' ? 'dim' : '') })}
          />
          {data.quarantined.length > 0 && (
            <>
              <div className="section-label" style={{ marginTop: 16 }}>Quarantined files for this data date</div>
              {data.quarantined.map((q, i) => (
                <div className="row-item" key={i}>
                  <b className="mono small">{q.file_name}</b>
                  <span className="flag bad">{q.status}</span>
                  <span className="grow small muted">{q.error}</span>
                </div>
              ))}
            </>
          )}
          {data.history.length > 0 && (
            <>
              <div className="section-label" style={{ marginTop: 16 }}>Change history ({data.history.length})</div>
              <div className="rows-list">
                {data.history.map((h) => (
                  <div className="row-item" key={h.change_id}>
                    <span className="flag">{h.change_type}</span>
                    <span className="t">{tsShort(h.changed_at)}</span>
                    <span className="grow small muted">
                      met {h.old?.energy_met_mu ?? '—'} → {h.new?.energy_met_mu ?? '—'} · shortage {h.old?.energy_shortage_mu ?? '—'} → {h.new?.energy_shortage_mu ?? '—'}
                    </span>
                    <span className="small faint">{h.reason}</span>
                  </div>
                ))}
              </div>
            </>
          )}
        </>
      )}
    </Modal>
  );
}

export default function Daily({ meta }) {
  const { loading, data, error } = useLoad(
    () => Promise.all([
      fetchCached('powerDaily', () => api('/api/power/daily')),
      fetchCached('powerSummary', () => api('/api/power/summary')),
    ]),
    [],
  );
  const [stateCode, setStateCode] = useState('');
  const [lineage, setLineage] = useState(null);
  if (loading) return <Skeleton />;
  if (error) return <div className="view"><ErrorBox error={error} /></div>;
  const [rows, summary] = data;

  const totMet = summary.reduce((a, s) => a + (s.energy_met_mu || 0), 0);
  const totReq = summary.reduce((a, s) => a + (s.energy_required_mu || 0), 0);
  const totShort = summary.reduce((a, s) => a + (s.energy_shortage_mu || 0), 0);
  const peak = Math.max(...summary.map((s) => s.peak_demand_mw || 0));

  const sel = stateCode ? rows.filter((r) => r.state_code === stateCode) : rows;
  const dates = [...new Set(sel.map((r) => r.data_date))].sort();
  const byDate = Object.fromEntries(sel.map((r) => [r.data_date, r]));
  const byStateDate = (code, d) => rows.find((r) => r.state_code === code && r.data_date === d);

  const single = Boolean(stateCode);
  const stateName = single ? (sel[0]?.state_name || '') : '';

  const c1 = single
    ? {
      groups: dates.map((d) => ({
        label: dateShort(d),
        values: [
          { name: 'Required', value: byDate[d]?.energy_required_mu, color: 'var(--a)' },
          { name: 'Supplied', value: byDate[d]?.energy_met_mu, color: 'var(--b)' },
          { name: 'Shortage', value: byDate[d]?.energy_shortage_mu, color: 'var(--c)' },
        ],
      })),
    }
    : {
      labels: dates.map(dateShort),
      zero: true,
      series: meta.states.map((s, i) => ({
        name: s.state_name, color: ['var(--a)', 'var(--b)', 'var(--c)', 'var(--e)', 'var(--d)'][i % 5],
        values: dates.map((d) => byStateDate(s.state_code, d)?.energy_required_mu ?? null),
      })),
    };

  const c2 = single
    ? {
      groups: dates.map((d) => ({
        label: dateShort(d),
        values: [{ name: 'Max demand met', value: byDate[d]?.max_demand_met_mw, color: 'var(--a)' }],
      })),
    }
    : {
      labels: dates.map(dateShort),
      zero: true,
      series: meta.states.map((s, i) => ({
        name: s.state_name, color: ['var(--a)', 'var(--b)', 'var(--c)', 'var(--e)', 'var(--d)'][i % 5],
        values: dates.map((d) => byStateDate(s.state_code, d)?.max_demand_met_mw ?? null),
      })),
    };

  const c1Legend = single
    ? [{ name: 'Required (MU)', color: 'var(--a)' }, { name: 'Supplied (MU)', color: 'var(--b)' }, { name: 'Shortage (MU)', color: 'var(--c)' }]
    : meta.states.map((s, i) => ({ name: s.state_name, color: ['var(--a)', 'var(--b)', 'var(--c)', 'var(--e)', 'var(--d)'][i % 5] }));
  const c2Legend = single
    ? [{ name: 'Max demand met (MW)', color: 'var(--a)' }]
    : meta.states.map((s, i) => ({ name: s.state_name, color: ['var(--a)', 'var(--b)', 'var(--c)', 'var(--e)', 'var(--d)'][i % 5] }));

  const cols = [
    { label: 'Date', k: 'data_date' },
    { label: 'State', k: 'state_name' },
    { label: 'Required MU', k: 'energy_required_mu', cls: 'num', fmt: (v) => fmt(v, 2) },
    { label: 'Supplied MU', k: 'energy_met_mu', cls: 'num', fmt: (v) => fmt(v, 2) },
    { label: 'Shortage MU', k: 'energy_shortage_mu', cls: 'num', fmt: (v) => fmt(v, 2) },
    { label: 'Shortfall %', k: 'shortfall_pct', cls: 'num', fmt: (v) => fmt(v, 3) },
    { label: 'Peak demand MW', k: 'max_demand_met_mw', cls: 'num', fmt: (v) => nf(v, 0) },
    { label: 'Load factor', k: 'load_factor', cls: 'num', fmt: (v) => fmt(v, 3) },
    { label: 'Source', k: 'source_type', fmt: (v) => srcLabel(v) },
    { label: 'v', k: 'version_no', cls: 'num' },
    { label: 'Quality', k: 'quality_flag', render: (r) => <span title={r.quality_notes || 'OK'}><Flags value={r.quality_flag} /></span> },
  ];

  return (
    <div className="view">
      <div className="kpis">
        <Kpi k="Energy met · 5 states" v={<>{nf(totMet, 1)}<small>MU</small></>} s="Sum of daily energy met, 17–23 Nov 2025" />
        <Kpi k="Energy required (derived)" v={<>{nf(totReq, 1)}<small>MU</small></>} s="met + reported shortage; a lower bound on demand" />
        <Kpi k="Reported shortage" v={<>{nf(totShort, 2)}<small>MU</small></>} s={`${fmt(totReq ? (100 * totShort) / totReq : 0, 3)}% of requirement over the week`} />
        <Kpi k="Highest peak demand met" v={<>{nf(peak, 0)}<small>MW</small></>} s="Single maximum across states and days" />
        <Kpi k="Coverage" v={<>{meta.counts.gold_rows}<small>/ {meta.counts.expected_rows}</small></>} s={`${meta.counts.flagged_rows} state-days carry a non-OK quality flag`} />
      </div>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head">
            <div className="h-left">
              <h3>{single ? `Energy required vs supplied — ${stateName}` : 'Energy required by state and day'}</h3>
              <p className="card-sub">
                {single
                  ? 'MU per day. Reported shortage is plotted as a third bar; it is 0.0 on all 35 state-days in this window.'
                  : 'MU per day. Pick one state above to see required vs supplied vs reported shortage side by side.'}
              </p>
            </div>
            <div className="field">
              <label htmlFor="p-state">State</label>
              <select id="p-state" value={stateCode} onChange={(e) => setStateCode(e.target.value)}>
                <option value="">All states</option>
                {meta.states.map((s) => <option key={s.state_code} value={s.state_code}>{s.state_name}</option>)}
              </select>
            </div>
          </div>
          <ChartFrame height={290}>
            {(w) => (single ? <BarChart width={w} height={290} unit="MU" groups={c1.groups} /> : <LineChart width={w} height={290} unit="MU" labels={c1.labels} zero series={c1.series} />)}
          </ChartFrame>
          <Legend items={c1Legend} />
        </div>
        <div className="card">
          <div className="card-head">
            <div className="h-left">
              <h3>{single ? `Max demand met — ${stateName}` : 'Max demand met by state and day'}</h3>
              <p className="card-sub">MW. Load factor = energy met ÷ (max demand × 24 h); shown in the table below.</p>
            </div>
          </div>
          <ChartFrame height={290}>
            {(w) => (single ? <BarChart width={w} height={290} unit="MW" groups={c2.groups} /> : <LineChart width={w} height={290} unit="MW" labels={c2.labels} zero series={c2.series} />)}
          </ChartFrame>
          <Legend items={c2Legend} />
        </div>
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div className="h-left">
            <h3>Daily gold records</h3>
            <p className="card-sub">One winning row per state-day. Click a row to see all competing source records and why this one won.</p>
          </div>
          <span className="chip">click a row for lineage</span>
        </div>
        <Table
          cols={cols}
          rows={sel}
          scroll
          rowProps={(r) => ({ className: 'click', onClick: () => setLineage({ state: r.state_code, date: r.data_date }) })}
        />
        <div className="mt"><Callout>Energy required is derived (met + reported shortage). Reported shortage is 0.0 MU on every state-day in this window (35 of 35), so energy required equals energy met and shortfall % is a lower bound on unmet demand.</Callout></div>
      </div>

      {lineage && <LineageModal req={lineage} onClose={() => setLineage(null)} />}
    </div>
  );
}
