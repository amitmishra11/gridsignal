import { api, fetchCached } from '../../api';
import { useLoad } from '../../hooks';
import { int, srcLabel, tsShort } from '../../format';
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
          ['Reporting date', s.reporting_date],
          ['Publication', s.publication_date],
          ['Units', s.units],
          ['Status', s.status],
          ['Gaps', s.gaps],
          ['Automation', s.automation],
        ]}
      />
    </div>
  );
}

export default function Sources() {
  const { loading, data: s, error } = useLoad(() => fetchCached('powerSources', () => api('/api/power/sources')), []);
  if (loading) return <Skeleton />;
  if (error) return <div className="view"><ErrorBox error={error} /></div>;

  return (
    <div className="view">
      <Callout>
        <b>Source selection.</b> Grid-India&apos;s Daily PSP report is the official NLDC publication with a state-wise
        &quot;Power Supply Position&quot; table. The XLS keeps two decimals and is the primary source; the PDF (one decimal)
        is the fallback and cross-check. Other portals were tested and rejected where they did not publish daily state demand.
      </Callout>

      <div className="g2 gap-top">
        <SourceCard title={s.primary.name} s={s.primary} tag="Primary" />
        <SourceCard title={s.fallback.name} s={s.fallback} tag="Fallback / cross-check" />
      </div>

      <div className="g2 gap-top">
        <div className="card">
          <div className="card-head"><div><h3>Field mapping</h3><p className="card-sub">Section C columns → canonical columns and units.</p></div></div>
          <Table
            cols={[
              { label: 'Source column', k: 'source_column' },
              { label: 'Canonical column', k: 'column', fmt: (v) => <span className="mono small">{v}</span> },
              { label: 'Unit', k: 'unit' },
            ]}
            rows={s.mapping}
          />
          <div className="mt"><Callout>Derived: <span className="mono small">energy_required_mu = energy_met_mu + energy_shortage_mu</span>. Reported energy shortage is 0.0 MU on all 35 state-days in this window (checked against the XLS and PDF rows), so this is a lower bound on true demand.</Callout></div>
        </div>
        <div className="card">
          <div className="card-head"><div><h3>Rejected sources and known quirks</h3><p className="card-sub">What we tested, why we did not use it, and how the parser handles the report.</p></div></div>
          <div className="section-label">Rejected</div>
          <div className="rows-list">
            {s.rejected.map((r, i) => (
              <div className="row-item" key={i}>
                <b>{r.name}</b>
                <span className="grow small muted">{r.reason}</span>
              </div>
            ))}
          </div>
          <div className="section-label" style={{ marginTop: 14 }}>Handled quirks</div>
          <ul className="clean">
            {s.quirks.map((q, i) => <li key={i}>{q}</li>)}
          </ul>
        </div>
      </div>

      <div className="card gap-top">
        <div className="card-head">
          <div>
            <h3>Bronze files ({s.files.length})</h3>
            <p className="card-sub">Original bytes are kept, keyed by SHA-256, with publication time and report date. Re-ingesting the same bytes is a no-op.</p>
          </div>
          <span className="chip">sha256 keyed</span>
        </div>
        <Table
          cols={[
            { label: 'Data date', k: 'data_date' },
            { label: 'File', k: 'file_name', fmt: (v) => <span className="mono small">{v}</span> },
            { label: 'Type', k: 'report_type', fmt: (v) => srcLabel(v) },
            { label: 'Published (IST)', k: 'publish_ts', fmt: (v) => tsShort(v) },
            { label: 'Reported on', k: 'ingested_at', fmt: (v) => tsShort(v) },
            { label: 'Size', k: 'size_bytes', cls: 'num', fmt: (v) => `${int(Math.round(v / 1024))} KB` },
            {
              label: 'Status', k: 'status',
              render: (r) => (r.status === 'PARSED' ? <span className="flag ok">PARSED</span> : <span className="flag bad" title={r.error || ''}>{r.status}</span>),
            },
            { label: 'SHA-256', k: 'sha256_short', fmt: (v) => <span className="mono small" title={v}>{v}</span> },
          ]}
          rows={s.files}
          scroll
        />
        <div className="mt">
          <Callout tone="warn">
            <b>Automation.</b> {s.primary.automation} <span className="mono small">python -m psp acquire</span> lists files and
            downloads new ones; schedule <span className="mono small">acquire</span> then <span className="mono small">run</span> daily.
            Late and corrected files are picked up automatically because runs are idempotent.
          </Callout>
        </div>
      </div>
    </div>
  );
}
