import { api } from '../../api';
import { useLoad } from '../../hooks';
import { dateShort, fmt, nf, PALETTE } from '../../format';
import { Callout, ErrorBox, Kpi, Skeleton, Table } from '../../components';
import { BarChart, ChartFrame, HBars, Legend, LineChart } from '../../charts';

export default function Analyses({ meta }) {
  const { loading, data: a, error } = useLoad(() => api('/api/weather/analytics'), []);

  if (error) return <div className="view"><ErrorBox error={error} /></div>;
  if (!a) return <Skeleton />;

  const states = meta.states;
  const sName = (code) => states.find((s) => s.region_id === code)?.name || code;
  const trend = states.map((s, i) => ({ name: s.name, color: PALETTE[i], values: a.state_trend.series[s.region_id] || [] }));
  const diurnal = states.map((s, i) => ({ name: s.name, color: PALETTE[i], values: a.diurnal.series[s.region_id] || [] }));
  const hourLabels = a.diurnal.hours.map((h) => `${String(h).padStart(2, '0')}`);

  const distT = a.district_temperature;
  const dt = distT.map((d) => ({ label: `${d.name} (${d.state})`, value: d.mean }));
  const hot = distT[0];
  const cool = distT[distT.length - 1];

  const pd = a.precipitation;
  const rainTop = pd.districts.slice(0, 12).map((d) => ({ label: `${d.name} (${d.state})`, value: d.total_mm }));
  const wettest = pd.districts[0];
  const buckets = pd.buckets.map((b, i) => ({ label: b.label, values: [{ value: b.days, color: PALETTE[i % PALETTE.length], name: 'district-days' }] }));

  const windGroups = a.wind.map((w) => ({
    label: w.state_code,
    values: [
      { value: w.ws10_mean, color: 'var(--a)', name: '10 m mean of daily means' },
      { value: w.ws10_max, color: 'var(--b)', name: '10 m highest daily max' },
      { value: w.ws100_mean, color: 'var(--c)', name: '100 m mean of daily means' },
      { value: w.ws100_max, color: 'var(--e)', name: '100 m highest daily max' },
    ],
  }));
  const windLegend = [
    { name: '10 m mean', color: 'var(--a)' }, { name: '10 m max', color: 'var(--b)' },
    { name: '100 m mean', color: 'var(--c)' }, { name: '100 m max', color: 'var(--e)' },
  ];
  const windiest = [...a.wind].sort((x, y) => (y.ws100_mean || 0) - (x.ws100_mean || 0))[0];
  const ghiGroups = a.ghi.map((g) => ({ label: g.state_code, values: [{ value: g.ghi_kwh_m2_day, color: 'var(--e)', name: 'GHI' }] }));
  const ghiBest = [...a.ghi].sort((x, y) => (y.ghi_kwh_m2_day || 0) - (x.ghi_kwh_m2_day || 0))[0];
  const verLeads = a.verification.by_lead;
  const verChart = verLeads.map((r) => ({ label: `lead ${r.lead_days} d`, values: [{ value: r.mae, color: 'var(--c)', name: 'MAE' }] }));
  const gfsErr = a.gfs[0] && a.gfs[0].error;

  return (
    <div className="view">
      <Callout>
        <b>Period {a.period.start} → {a.period.end} (IST days).</b> Averages and totals use the {a.period.full_days} full IST
        days ({a.period.full_start} → {a.period.full_end}). {a.period.partial_days.length
          ? `Partial edge days (${a.period.partial_days.join(', ')}) are excluded.`
          : 'The ERA5 acquisition window is trimmed to exact IST day boundaries, so every declared day has 24 valid hours.'}{' '}
        The six core analyses are computed live from the gold tables of the current warehouse; every average is area-weighted
        over the region polygon.
      </Callout>

      <div className="kpis gap-top">
        <Kpi k="Hottest district (week mean)" v={hot ? <span style={{ fontSize: 19 }}>{hot.name}</span> : '—'} s={hot ? `${fmt(hot.mean, 2)} °C mean · ${hot.state} · max ${fmt(hot.max, 1)} °C on ${dateShort(hot.max_date)}` : ''} />
        <Kpi k="Coolest district (week mean)" v={cool ? <span style={{ fontSize: 19 }}>{cool.name}</span> : '—'} s={cool ? `${fmt(cool.mean, 2)} °C mean · ${cool.state} · min ${fmt(cool.min, 1)} °C on ${dateShort(cool.min_date)}` : ''} />
        <Kpi k="Wettest district" v={wettest ? <span style={{ fontSize: 19 }}>{wettest.name}</span> : '—'} s={wettest ? `${fmt(wettest.total_mm, 1)} mm over the full days · peak ${fmt(wettest.max_day_mm, 1)} mm on ${dateShort(wettest.max_date)}` : ''} />
        <Kpi k="Windiest state (100 m)" v={windiest ? <span style={{ fontSize: 19 }}>{windiest.state_name}</span> : '—'} s={windiest ? `${fmt(windiest.ws100_mean, 1)} km/h mean · max ${fmt(windiest.ws100_max, 1)} km/h` : ''} />
        <Kpi k="Sunniest state (GHI)" v={ghiBest ? <span style={{ fontSize: 19 }}>{ghiBest.state_name}</span> : '—'} s={ghiBest ? `${fmt(ghiBest.ghi_kwh_m2_day, 2)} kWh/m²/day · cloud ${fmt(ghiBest.mean_cloud_pct, 0)}%` : ''} />
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div>
            <h3>1 · District-wise average temperature</h3>
            <p className="card-sub">
              {distT.length} districts ranked by mean daily mean 2 m temperature over {distT[0]?.n_days ?? 0} days. Tag on the right shows the
              peak day: hottest {hot ? `${hot.name} ${fmt(hot.max, 1)} °C (${dateShort(hot.max_date)})` : '—'}, coolest {cool ? `${fmt(cool.min, 1)} °C` : '—'}.
            </p>
          </div>
        </div>
        <ChartFrame height={Math.max(200, distT.length * 25 + 16)}>
          {(w) => <HBars width={w} items={dt} unit=" °C" vFmt={(v) => `${fmt(v, 1)} °C`} labelMax={26} empty="No district data" />}
        </ChartFrame>
        <div className="mt">
          <Table
            scroll
            cols={[
              { label: 'District', k: 'name' },
              { label: 'State', k: 'state' },
              { label: 'Mean °C', k: 'mean', cls: 'num', fmt: (v) => fmt(v, 2) },
              { label: 'Max °C', k: 'max', cls: 'num', fmt: (v) => fmt(v, 1) },
              { label: 'On', k: 'max_date', fmt: dateShort },
              { label: 'Min °C', k: 'min', cls: 'num', fmt: (v) => fmt(v, 1) },
              { label: 'On', k: 'min_date', fmt: dateShort },
            ]}
            rows={distT}
          />
        </div>
      </div>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>2a · State temperature trend</h3>
              <p className="card-sub">Daily mean 2 m temperature, area-weighted over each state, on the {a.period.full_days} declared IST days, each with 24 valid hours.</p>
            </div>
          </div>
          <ChartFrame height={280}>
            {(w) => <LineChart width={w} height={280} unit=" °C" labels={a.state_trend.dates.map(dateShort)} series={trend} empty="No data" />}
          </ChartFrame>
          <Legend items={trend.map((s) => ({ name: s.name, color: s.color }))} />
        </div>
        <div className="card">
          <div className="card-head">
            <div>
              <h3>2b · Diurnal cycle (IST hours)</h3>
              <p className="card-sub">Mean 2 m temperature by hour of day over the week, from final ERA5 hourly fields.</p>
            </div>
          </div>
          <ChartFrame height={280}>
            {(w) => <LineChart width={w} height={280} unit=" °C" labels={hourLabels} series={diurnal} empty="No data" />}
          </ChartFrame>
          <Legend items={diurnal.map((s) => ({ name: s.name, color: s.color }))} />
        </div>
      </div>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>3 · Wind speed across states</h3>
              <p className="card-sub">10 m and 100 m wind. Mean of daily means, and the highest daily maximum.</p>
            </div>
          </div>
          <ChartFrame height={280}>
            {(w) => <BarChart width={w} height={280} unit=" km/h" groups={windGroups} empty="No data" />}
          </ChartFrame>
          <Legend items={windLegend} />
          <div className="mt">
            <Table
              cols={[
                { label: 'State', k: 'state_name' },
                { label: '10 m mean', k: 'ws10_mean', cls: 'num', fmt: (v) => fmt(v, 1) },
                { label: '10 m max', k: 'ws10_max', cls: 'num', fmt: (v) => fmt(v, 1) },
                { label: '100 m mean', k: 'ws100_mean', cls: 'num', fmt: (v) => fmt(v, 1) },
                { label: '100 m max', k: 'ws100_max', cls: 'num', fmt: (v) => fmt(v, 1) },
              ]}
              rows={a.wind}
            />
            <div className="small muted mt">Units: km/h. The 100 m wind is the hub-height figure; the 10 m wind is the surface reference.</div>
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <div>
              <h3>4 · Precipitation distribution</h3>
              <p className="card-sub">Daily totals per district and a histogram of district-days by rain amount.</p>
            </div>
          </div>
          <ChartFrame height={Math.max(160, Math.min(12, pd.districts.length) * 25 + 16)}>
            {(w) => <HBars width={w} items={rainTop} unit=" mm" vFmt={(v) => `${fmt(v, 1)} mm`} color="var(--c)" labelMax={26} empty="No rain data" />}
          </ChartFrame>
          <div className="g2 mt">
            <div>
              <div className="section-label">District-days by daily rain</div>
              <ChartFrame height={220}>
                {(w) => <BarChart width={w} height={220} unit=" days" groups={buckets} empty="No data" />}
              </ChartFrame>
            </div>
            <div>
              <div className="section-label">Highest hourly areal-mean rain</div>
              {pd.state_peak_hour.map((r) => (
                <div className="row-item" key={r.state_code}>
                  <b>{r.state_name}</b>
                  <span className="chip"><b>{fmt(r.peak_hour_mm, 2)} mm/h</b></span>
                </div>
              ))}
              <div className="small muted mt">
                Areal-mean rain is an average over the whole state, so this peak is much lower than a point value. ERA5
                smooths convective rain: treat heavy-rain totals as a lower bound.
              </div>
            </div>
          </div>
          <div className="mt">
            <Table
              scroll
              cols={[
                { label: 'District', k: 'name' },
                { label: 'State', k: 'state' },
                { label: 'Total mm (full days)', k: 'total_mm', cls: 'num', fmt: (v) => fmt(v, 1) },
                { label: 'Wettest day mm', k: 'max_day_mm', cls: 'num', fmt: (v) => fmt(v, 1) },
                { label: 'On', k: 'max_date', fmt: dateShort },
                { label: 'Wet days (>0.1 mm)', k: 'wet_days', cls: 'num' },
              ]}
              rows={pd.districts}
            />
          </div>
        </div>
      </div>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>5 · Solar radiation (GHI) patterns</h3>
              <p className="card-sub">Mean daily global horizontal irradiation = sum of hourly mean W/m² / 1000 over the full IST days, plus the peak hourly value and mean cloud cover.</p>
            </div>
          </div>
          <ChartFrame height={250}>
            {(w) => <BarChart width={w} height={250} unit=" kWh/m²/day" groups={ghiGroups} empty="No data" />}
          </ChartFrame>
          <div className="mt">
            <Table
              cols={[
                { label: 'State', k: 'state_name' },
                { label: 'GHI kWh/m²/day', k: 'ghi_kwh_m2_day', cls: 'num', fmt: (v) => fmt(v, 2) },
                { label: 'Peak W/m²', k: 'peak_w_m2', cls: 'num', fmt: (v) => fmt(v, 0) },
                { label: 'Mean cloud %', k: 'mean_cloud_pct', cls: 'num', fmt: (v) => fmt(v, 0) },
                { label: 'Days', k: 'n_days', cls: 'num' },
              ]}
              rows={a.ghi}
            />
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <div>
              <h3>6 · Forecast vs reanalysis error (temperature)</h3>
              <p className="card-sub">Mean absolute error by lead day from the verification function, plus the GFS comparison sample.</p>
            </div>
          </div>
          <ChartFrame height={230}>
            {(w) => <BarChart width={w} height={230} unit=" °C" groups={verChart} empty="No verification pairs" />}
          </ChartFrame>
          <div className="mt">
            <Table
              cols={[
                { label: 'Lead', k: 'lead_days', cls: 'num', fmt: (v) => `${v} d` },
                { label: 'Pairs', k: 'n', cls: 'num' },
                { label: 'Bias °C', k: 'bias', cls: 'num', fmt: (v) => `${v >= 0 ? '+' : ''}${fmt(v, 2)}` },
                { label: 'MAE °C', k: 'mae', cls: 'num', fmt: (v) => fmt(v, 2) },
                { label: 'RMSE °C', k: 'rmse', cls: 'num', fmt: (v) => fmt(v, 2) },
              ]}
              rows={verLeads}
            />
          </div>
          <div className="section-label" style={{ marginTop: 12 }}>Second provider: NOAA GFS (one bundled run)</div>
          {gfsErr ? (
            <Callout tone="warn">{gfsErr}</Callout>
          ) : (
            <Table
              cols={[
                { label: 'Region', k: 'name' },
                { label: 'Pairs', k: 'n', cls: 'num' },
                { label: 'Bias °C', k: 'bias', cls: 'num', fmt: (v) => `${v >= 0 ? '+' : ''}${fmt(v, 2)}` },
                { label: 'MAE °C', k: 'mae', cls: 'num', fmt: (v) => fmt(v, 2) },
              ]}
              rows={a.gfs}
            />
          )}
          <div className="small muted mt">Both forecasts are model products compared with ERA5, another model product. This measures agreement, not truth against weather stations.</div>
        </div>
      </div>

      {a.example_point && (
        <div className="card gap-top">
          <div className="card-head">
            <div>
              <h3>Example point query</h3>
              <p className="card-sub">Any point is interpolated from the four surrounding 0.25° nodes. This is the Panaji example.</p>
            </div>
            <button className="btn sm" type="button" onClick={() => { window.location.hash = '#/weather/map'; }}>Open Map &amp; point →</button>
          </div>
          <div className="row-item">
            <b>{a.example_point.place}</b>
            <span className="chip mono small">{a.example_point.lat}, {a.example_point.lon}</span>
            <span className="chip"><b>{fmt(a.example_point.value, 2)} {a.example_point.unit}</b></span>
            <span className="chip">{a.example_point.product}</span>
            <span className="grow small muted">{a.example_point.valid_ts} UTC · nearest region {a.example_point.region}</span>
          </div>
        </div>
      )}

      <div className="card gap-top">
        <div className="card-head"><div><h3>Definitions</h3><p className="card-sub">How each figure is calculated, in the same terms as the product code.</p></div></div>
        <Table
          cols={[
            { label: 'Analysis', k: 'name' },
            { label: 'Method', k: 'how', cls: 'wrap-cell' },
          ]}
          rows={a.definitions}
        />
      </div>
    </div>
  );
}
