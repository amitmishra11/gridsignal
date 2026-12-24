import { useState } from 'react';
import { api } from '../../api';
import { useLoad } from '../../hooks';
import { fmt } from '../../format';
import { Callout, ErrorBox, Kpi, Skeleton, Table } from '../../components';
import { BarChart, ChartFrame, Legend, LineChart } from '../../charts';

const PALETTE = ['var(--a)', 'var(--b)', 'var(--c)', 'var(--e)'];

export default function Skill({ meta }) {
  const [metric, setMetric] = useState('temperature_2m_mean');
  const [regionFilter, setRegionFilter] = useState('states');
  const { loading, data: ver, error } = useLoad(() => api('/api/weather/verification', { metric }), [metric]);

  if (error) return <div className="view"><ErrorBox error={error} /></div>;
  if (!ver) return <Skeleton />;

  const unit = ver.info?.unit || '';
  const byLead = ver.by_lead || [];
  const byRegion = ver.by_region || [];
  const leads = byLead.map((r) => r.lead_days);
  const states = meta.states.map((s) => s.region_id);
  const nameOf = (id) => meta.regions.find((r) => r.region_id === id)?.name || id;
  const agg = Object.fromEntries(byLead.map((r) => [r.lead_days, r]));

  const maeSeries = [
    ...states.map((s, i) => ({
      name: nameOf(s),
      color: PALETTE[i],
      values: leads.map((l) => byRegion.find((r) => r.region === s && r.lead_days === l)?.mae ?? null),
    })),
    { name: 'All states (weighted)', color: 'var(--text)', dash: '5 5', width: 2.4, values: leads.map((l) => agg[l]?.mae ?? null) },
  ];
  const biasGroups = leads.map((l) => ({
    label: `lead ${l} d`,
    values: states.map((s, i) => {
      const r = byRegion.find((x) => x.region === s && x.lead_days === l);
      return { value: r ? r.bias : null, color: PALETTE[i], name: nameOf(s) };
    }),
  }));
  const rows = byRegion
    .filter((r) => (regionFilter === 'all' ? true : regionFilter === 'states' ? states.includes(r.region) : !states.includes(r.region)))
    .sort((a, b) => (a.lead_days - b.lead_days) || a.mae - b.mae);

  const l1 = leads[0];
  const lN = leads[leads.length - 1];
  const st1 = byRegion.filter((r) => r.lead_days === l1 && states.includes(r.region)).sort((a, b) => a.mae - b.mae);
  const worstBias = [...st1].sort((a, b) => Math.abs(b.bias) - Math.abs(a.bias))[0];

  return (
    <div className="view">
      <div className="card">
        <div className="toolbar" style={{ marginBottom: 0 }}>
          <div className="field">
            <label htmlFor="sk-metric">Metric</label>
            <select id="sk-metric" value={metric} onChange={(e) => setMetric(e.target.value)}>
              {meta.metrics.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
            </select>
          </div>
        </div>
        <div className="mt"><Callout>{ver.note || 'Forecast-versus-reanalysis error, excluding PARTIAL_DAY rows.'}</Callout></div>
      </div>

      {!byLead.length ? (
        <div className="gap-top"><Callout tone="warn">No verification pairs exist for this metric in the current window.</Callout></div>
      ) : (
        <>
          <div className="kpis gap-top">
            <Kpi k={`MAE at lead ${l1} day`} v={<>{fmt(agg[l1]?.mae, 2)}<small>{unit}</small></>} s={`${agg[l1]?.n ?? 0} forecast–observed pairs, state area weighted`} />
            <Kpi k={`MAE at lead ${lN} days`} v={<>{fmt(agg[lN]?.mae, 2)}<small>{unit}</small></>} s={`bias ${fmt(agg[lN]?.bias, 2)} ${unit} · RMSE ${fmt(agg[lN]?.rmse, 2)} ${unit}`} />
            <Kpi k={`Best state at lead ${l1}`} v={st1[0]?.region ? <span style={{ fontSize: 19 }}>{nameOf(st1[0].region)}</span> : '—'} s={st1[0] ? `MAE ${fmt(st1[0].mae, 2)} ${unit} · bias ${fmt(st1[0].bias, 2)} ${unit}` : ''} />
            <Kpi k={`Largest bias at lead ${l1}`} v={worstBias ? <span style={{ fontSize: 19 }}>{nameOf(worstBias.region)}</span> : '—'} s={worstBias ? `bias ${worstBias.bias >= 0 ? '+' : ''}${fmt(worstBias.bias, 2)} ${unit} (forecast minus ERA5)` : ''} />
          </div>

          <div className="g2 gap-top">
            <div className="card">
              <div className="card-head">
                <div>
                  <h3>Mean absolute error by lead day</h3>
                  <p className="card-sub">Lower is better. State areas only; the dashed line is the pair-weighted state total.</p>
                </div>
              </div>
              <ChartFrame height={290}>
                {(w) => (
                  <LineChart
                    width={w} height={290} unit={unit} zero
                    labels={leads.map((l) => `lead ${l} d`)}
                    series={maeSeries}
                    empty="No values"
                  />
                )}
              </ChartFrame>
              <Legend items={maeSeries.map((s) => ({ name: s.name, color: s.color, dash: !!s.dash }))} />
            </div>
            <div className="card">
              <div className="card-head">
                <div>
                  <h3>Mean bias by lead day</h3>
                  <p className="card-sub">Forecast minus ERA5. Positive means the forecast ran warm or high on average.</p>
                </div>
              </div>
              <ChartFrame height={290}>
                {(w) => <BarChart width={w} height={290} unit={unit} groups={biasGroups} empty="No values" />}
              </ChartFrame>
              <Legend items={states.map((s, i) => ({ name: nameOf(s), color: PALETTE[i] }))} />
            </div>
          </div>

          <div className="card gap-top">
            <div className="card-head">
              <div className="h-left">
                <h3>By region ({rows.length} rows)</h3>
                <p className="card-sub">All regions in the window, sorted by lead day and MAE. Districts share grid cells, so their scores move together.</p>
              </div>
              <div className="seg" role="tablist" aria-label="Region filter">
                {[['states', 'States (4)'], ['districts', 'Districts (21)'], ['all', 'All']].map(([k, label]) => (
                  <button key={k} type="button" className={regionFilter === k ? 'on' : ''} onClick={() => setRegionFilter(k)}>{label}</button>
                ))}
              </div>
            </div>
            <Table
              scroll
              cols={[
                { label: 'Region', k: 'region', render: (r) => `${nameOf(r.region)}${states.includes(r.region) ? '' : ' (district)'}` },
                { label: 'Lead', k: 'lead_days', cls: 'num', fmt: (v) => `${v} d` },
                { label: 'Pairs', k: 'n', cls: 'num' },
                { label: `Bias (${unit})`, k: 'bias', cls: 'num', fmt: (v) => `${v >= 0 ? '+' : ''}${fmt(v, 2)}` },
                { label: `MAE (${unit})`, k: 'mae', cls: 'num', fmt: (v) => fmt(v, 2) },
                { label: `RMSE (${unit})`, k: 'rmse', cls: 'num', fmt: (v) => fmt(v, 2) },
              ]}
              rows={rows}
            />
          </div>
        </>
      )}
      {loading && <div className="small muted mt">Refreshing…</div>}
    </div>
  );
}
