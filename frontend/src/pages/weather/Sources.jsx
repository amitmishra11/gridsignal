import { api, fetchCached } from '../../api';
import { useLoad } from '../../hooks';
import { int, tsShort } from '../../format';
import { Callout, ErrorBox, Kv, Skeleton, Table } from '../../components';

function SourceCard({ title, s, tag }) {
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h3>{title}</h3>
          <p className="card-sub">{s.publisher}</p>
        </div>
        {tag ? <span className="chip">{tag}</span> : null}
      </div>
      <Kv
        items={[
          ['Report', s.report],
          ['Access', s.url ? <span className="mono small">{s.url}</span> : null],
          ['Used for', s.used_for],
          ['Licence', s.licence],
          ['Version', s.version],
          ...(s.snapshot_choice ? [['Snapshot choice', s.snapshot_choice]] : []),
          ['Units', s.units],
          ['Status', s.status],
          ['Gaps', s.gaps],
          ['Automation', s.automation],
        ]}
      />
    </div>
  );
}

export default function Sources({ meta }) {
  const { loading, data: s, error } = useLoad(() => fetchCached('weatherSources', () => api('/api/weather/sources')), []);

  if (loading) return <Skeleton />;
  if (error) return <div className="view"><ErrorBox error={error} /></div>;

  return (
    <div className="view">
      <Callout>
        <b>Source selection.</b> Open-Meteo serves ECMWF ERA5 (reanalysis, &ldquo;what happened&rdquo;) and ECMWF IFS 0.25°
        forecast runs (&ldquo;what did we expect&rdquo;), both as raw JSON on a 0.25° grid. The provider is an
        intermediary: its harmonised units and field names are the contract, raw responses are archived, and a second
        provider (NOAA GFS) is bundled for an independent comparison. Boundaries come from geoBoundaries gbOpen (ADM1: CC BY 2.5 IN; ADM1 2011 + ADM2 2021). We retain the 2021 ADM2 snapshot on purpose so all four states use one consistent release; it lists 4 Sikkim districts (no Pakyong or Soreng). The boundary version, year and licence are shown on the card.
      </Callout>

      <div className="g2 gap-top">
        <SourceCard title="Observations · reanalysis" s={s.reanalysis} tag="Actual" />
        <SourceCard title="Forecast · model runs" s={s.forecast} tag="Forecast vintages" />
      </div>

      <div className="g2 gap-top">
        <SourceCard title="Boundaries · polygons" s={s.boundaries} tag={`${s.boundary_summary.regions} regions`} />
        <SourceCard title="Second provider · comparison" s={s.second_provider} tag="Comparison sample" />
      </div>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Variable mapping</h3>
              <p className="card-sub">Provider field → canonical unit and the daily metrics built from it.</p>
            </div>
          </div>
          <Table
            cols={[
              { label: 'Variable', k: 'variable' },
              { label: 'Source field', k: 'source_field' },
              { label: 'Canonical unit', k: 'canonical_unit' },
              { label: 'Daily metrics', k: 'daily' },
            ]}
            rows={s.mapping}
          />
          <div className="mt">
            <Callout>
              Area weighting: every 0.25° cell is intersected with each region polygon and weighted by land area × cos(latitude).
              A region-day needs at least 90% of its weight valid per hour; a full day needs 24 valid hours (PARTIAL_DAY otherwise).
            </Callout>
          </div>
        </div>
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Boundary cut and notes</h3>
              <p className="card-sub">
                {s.boundary_summary.regions} regions: {s.boundary_summary.states.length} states ({s.boundary_summary.states.join(', ')}) and {s.boundary_summary.districts} districts.
              </p>
            </div>
          </div>
          <div className="section-label">Regions</div>
          <div className="chips">
            {s.regions.map((r) => (
              <span className="chip" key={r.region_id}>
                {r.name} <b>{r.level === 'state' ? 'state' : r.state}</b>
              </span>
            ))}
          </div>
          <div className="section-label" style={{ marginTop: 14 }}>Notes and limits</div>
          <ul className="clean">
            {s.notes.map((n, i) => <li key={i}>{n}</li>)}
          </ul>
        </div>
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div>
            <h3>Bronze files ({s.files.length})</h3>
            <p className="card-sub">Raw responses keyed by SHA-256 with product, issue time, known time and fetch time. Re-ingesting the same bytes is a no-op.</p>
          </div>
          <span className="chip">sha256 keyed</span>
        </div>
        <Table
          scroll
          cols={[
            { label: 'File', k: 'file_name', fmt: (v) => <span className="mono small">{v}</span> },
            { label: 'Product', k: 'product' },
            { label: 'Model', k: 'model', fmt: (v) => v || '—' },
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
          rows={s.files}
        />
        <div className="mt">
          <Callout tone="warn">
            <b>Automation.</b> <span className="mono small">python -m wx acquire --era5 …</span> and{' '}
            <span className="mono small">python -m wx acquire --runs …</span> download new raw responses;{' '}
            <span className="mono small">python -m wx run</span> is idempotent and picks up late or corrected files. The
            bundled samples were back-filled on 2026-12-23; live acquisition uses the true fetch time.
          </Callout>
        </div>
      </div>
    </div>
  );
}
