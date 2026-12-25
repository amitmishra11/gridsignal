import { api, fetchCached } from '../../api';
import { useLoad } from '../../hooks';
import { dateShort, fmt, nf, PALETTE } from '../../format';
import { Callout, ErrorBox, Flags, Kpi, Skeleton, Table } from '../../components';
import { ChartFrame, HBars, Legend, LineChart } from '../../charts';

export default function Analytics() {
  const { loading, data: a, error } = useLoad(() => fetchCached('powerAnalytics', () => api('/api/power/analytics')), []);
  if (loading) return <Skeleton />;
  if (error) return <div className="view"><ErrorBox error={error} /></div>;

  const states = a.daily_comparison.series;
  const dates = a.dates;
  const allZero = states.every((s) => s.shortfall_pct.every((v) => (v || 0) === 0));
  const top = a.top_shortfall_state;
  const bottom = a.state_ranking[a.state_ranking.length - 1];
  const tie = top && bottom && Math.abs((top.avg_shortfall_mu || 0) - (bottom.avg_shortfall_mu || 0)) < 1e-9;

  return (
    <div className="view">
      <Callout>
        <b>How these are computed.</b> {a.derived_rule}. Reported shortage is 0.0 MU on every state-day in this window
        (35 of 35), so shortfall percentages are a lower bound on unmet demand (distribution-level outages are not captured).
      </Callout>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>1 · Daily shortfall comparison</h3>
              <p className="card-sub">
                Reported shortfall as % of requirement, by state and day.{allZero ? ' All five states report 0.0% on all seven days.' : ''}
              </p>
            </div>
          </div>
          <ChartFrame height={280}>
            {(w) => (
              <LineChart
                width={w} height={280} unit="%" zero labels={dates.map(dateShort)}
                series={states.map((s, i) => ({ name: s.state_name, color: PALETTE[i], values: s.shortfall_pct }))}
              />
            )}
          </ChartFrame>
          <Legend items={states.map((s, i) => ({ name: s.state_name, color: PALETTE[i] }))} />
        </div>
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Energy required by state and day</h3>
              <p className="card-sub">MU. The scale of each state explains why absolute shortages matter more than percentages.</p>
            </div>
          </div>
          <ChartFrame height={280}>
            {(w) => (
              <LineChart
                width={w} height={280} unit="MU" zero labels={dates.map(dateShort)}
                series={states.map((s, i) => ({ name: s.state_name, color: PALETTE[i], values: s.required_mu }))}
              />
            )}
          </ChartFrame>
          <Legend items={states.map((s, i) => ({ name: s.state_name, color: PALETTE[i] }))} />
        </div>
      </div>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>2 · Highest average shortfall</h3>
              <p className="card-sub">Average reported shortfall in MU per day over the 7 days (5 states).</p>
            </div>
          </div>
          <ChartFrame height={210}>
            {(w) => (
              <HBars
                width={w}
                items={a.state_ranking.map((s) => ({ label: s.state_name, value: s.avg_shortfall_mu, color: 'var(--c)', hint: `${fmt(s.avg_shortfall_mu, 3)} MU/day · total ${fmt(s.total_shortfall_mu, 2)} MU` }))}
                vFmt={(v) => `${fmt(v, 3)} MU`}
              />
            )}
          </ChartFrame>
          <div className="mt">
            <Callout tone={tie ? 'warn' : ''}>
              {top ? (tie
                ? `All five states tie at ${fmt(top.avg_shortfall_mu, 2)} MU average reported shortfall per day. The caveat below explains why.`
                : `${top.state_name} has the highest average reported shortfall: ${fmt(top.avg_shortfall_mu, 2)} MU/day.`) : 'No data.'}
            </Callout>
          </div>
        </div>
        <div className="card">
          <div className="card-head">
            <div>
              <h3>3 · Shortfall % over the seven-day period</h3>
              <p className="card-sub">Average and worst daily shortfall %, with the worst day and the share of the requirement.</p>
            </div>
          </div>
          <Table
            cols={[
              { label: 'State', k: 'state_name' },
              { label: 'Avg shortfall %', k: 'avg_shortfall_pct', cls: 'num', fmt: (v) => fmt(v, 3) },
              { label: 'Max shortfall %', k: 'max_shortfall_pct', cls: 'num', fmt: (v) => fmt(v, 3) },
              { label: 'Days with shortfall', k: 'days_with_shortfall', cls: 'num' },
              { label: 'Total shortfall MU', k: 'total_shortfall_mu', cls: 'num', fmt: (v) => fmt(v, 2) },
              { label: 'Worst day', k: 'worst_day', fmt: (v) => (v ? v.date : '—') },
            ]}
            rows={a.state_ranking}
          />
        </div>
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div>
            <h3>4 · Days when supply was tight or below demand</h3>
            <p className="card-sub">Days with a reported shortfall, a quality flag or missing data — plus each state&apos;s tightest supply margin of the week.</p>
          </div>
          <span className="chip">{a.unusual_days.length} unusual state-days</span>
        </div>
        <div className="g2">
          <div>
            <div className="section-label">Unusual state-days</div>
            <div className="rows-list">
              {a.unusual_days.map((u, i) => (
                <div className="row-item" key={i}>
                  <span className="t">{u.date}</span>
                  <b>{u.state_name}</b>
                  <Flags value={u.quality_flag} />
                  <span className="grow small muted">{u.detail}</span>
                </div>
              ))}
              {a.unusual_days.length === 0 && <span className="faint small">None.</span>}
            </div>
          </div>
          <div>
            <div className="section-label">Tightest margin per state</div>
            <div className="rows-list">
              {a.tightest_per_state.map((t, i) => (
                <div className="row-item" key={i}>
                  <span className="t">{t.date}</span>
                  <b>{t.state_name}</b>
                  <span className="chip">supply <b>{fmt(t.supply_pct_of_required, 3)}%</b> of requirement</span>
                  <span className="grow small muted">shortfall {fmt(t.shortfall_pct, 3)}% · {fmt(t.energy_required_mu, 1)} MU required</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head"><div><h3>Seven-day profile</h3><p className="card-sub">Totals and averages per state, sorted by energy required.</p></div></div>
          <Table
            cols={[
              { label: 'State', k: 'state_name' },
              { label: 'Avg required MU/day', k: 'avg_required_mu', cls: 'num', fmt: (v) => fmt(v, 1) },
              { label: 'Total required MU', k: 'total_required_mu', cls: 'num', fmt: (v) => nf(v, 1) },
              { label: 'Total met MU', k: 'total_energy_met_mu', cls: 'num', fmt: (v) => nf(v, 1) },
              { label: 'Peak MW', k: 'peak_demand_mw', cls: 'num', fmt: (v) => nf(v, 0) },
              { label: 'Load factor', k: 'avg_load_factor', cls: 'num', fmt: (v) => fmt(v, 3) },
              { label: 'Share %', k: 'share_pct', cls: 'num', fmt: (v) => `${fmt(v, 1)}%` },
            ]}
            rows={a.profile}
            scroll
          />
        </div>
        <div className="card">
          <div className="card-head"><div><h3>Share, weekday vs weekend, variability</h3><p className="card-sub">{a.weekend_note}</p></div></div>
          <ChartFrame height={170}>
            {(w) => (
              <HBars
                width={w}
                items={a.state_ranking.map((s) => ({ label: s.state_name, value: s.share_pct, color: 'var(--b)', hint: `${fmt(s.share_pct, 1)}% of the five-state requirement` }))}
                vFmt={(v) => `${fmt(v, 1)}%`}
              />
            )}
          </ChartFrame>
          <div className="mt">
            <Table
              cols={[
                { label: 'State', k: 'state_name' },
                { label: 'Weekday avg MU', k: 'weekday_avg_mu', cls: 'num', fmt: (v) => fmt(v, 1) },
                { label: 'Weekend avg MU', k: 'weekend_avg_mu', cls: 'num', fmt: (v) => fmt(v, 1) },
                { label: 'Range % of mean', k: 'range_pct', cls: 'num', fmt: (v) => fmt(v, 1) },
              ]}
              rows={a.weekday_weekend.map((r) => ({ ...r, range_pct: a.variability.find((v) => v.state_code === r.state_code)?.range_pct }))}
            />
          </div>
        </div>
      </div>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head"><div><h3>Provenance and quality mix</h3><p className="card-sub">Which source won, and which flags travelled with the gold rows.</p></div></div>
          <Table
            cols={[
              { label: 'Selected source', k: 'source_type', fmt: (v) => String(v).replace('GRIDINDIA_PSP_', '') },
              { label: 'Quality flag', k: 'quality_flag', render: (r) => <Flags value={r.quality_flag} /> },
              { label: 'Rows', k: 'rows', cls: 'num' },
            ]}
            rows={a.quality_mix}
          />
        </div>
        <div className="card">
          <div className="card-head"><div><h3>Reading the numbers</h3><p className="card-sub">Limits that travel with every chart above.</p></div></div>
          <ul className="clean mt">
            <li><b>Energy required is derived</b> (met + reported shortage); Grid-India does not publish unrestricted demand.</li>
            <li><b>Zero reported shortage in this window</b> (0.0 MU on all 35 state-days) reflects transmission-level telemetry; load-shedding at distribution level is not captured, so treat shortfall as a lower bound.</li>
            <li><b>Seven days and five states</b> are illustrations, not seasonal conclusions.</li>
            <li><b>PDF fallback rounds to 0.1 MU</b>; XLS keeps 2 decimals, and the difference is checked against a 0.06 MU tolerance.</li>
            <li><b>Tightest margin</b> is the day with the highest reported shortfall % (ties go to the larger requirement).</li>
          </ul>
        </div>
      </div>
    </div>
  );
}
