import { useEffect, useMemo, useRef, useState } from 'react';
import { api, fetchCached } from '../api';
import { useLoad } from '../hooks';
import { ErrorBox, Skeleton } from '../components';
import Overview from './weather/Overview';
import Explore from './weather/Explore';
import MapPoint from './weather/MapPoint';
import Skill from './weather/Skill';
import Analyses from './weather/Analyses';
import Reliability from './weather/Reliability';
import { AgentTab } from './weather/Agent';
import Sources from './weather/Sources';

const SUB_TABS = [
  { key: 'explore', label: 'Explore' },
  { key: 'map', label: 'Map & point' },
  { key: 'skill', label: 'Forecast skill' },
  { key: 'analyses', label: 'Analyses' },
  { key: 'reliability', label: 'Reliability lab' },
  { key: 'agent', label: 'Ask the data' },
  { key: 'sources', label: 'Sources' },
];

const SUB_META = {
  explore: {
    title: 'Explore hourly data', eyebrow: 'Data explorer',
    sub: 'Pick a region, metric and as-of time. See daily reanalysis rows, 24 hourly values, forecast vintages and every quality flag.',
  },
  map: {
    title: 'Map & point', eyebrow: 'Region and point lookup',
    sub: 'Click any of the 54 regions, or interpolate a weather value at any latitude and longitude from four grid nodes.',
  },
  skill: {
    title: 'Forecast skill', eyebrow: 'Verification',
    sub: 'Forecast minus ERA5 error by lead day and region. Bias, MAE and RMSE, with the second-provider GFS comparison.',
  },
  analyses: {
    title: 'Analyses', eyebrow: 'Six core studies',
    sub: 'District temperature, diurnal cycle, wind, rain, solar radiation and forecast error, computed live from the gold tables.',
  },
  reliability: {
    title: 'Reliability lab', eyebrow: 'Reproducibility',
    sub: 'Run a fresh temporary warehouse: first run, idempotent rerun, late run, preliminary-to-final correction and rerun.',
  },
  agent: {
    title: 'Ask the data', eyebrow: 'Rule-based Q&A',
    sub: 'Ask a question in plain English. The agent lists the rows used and their flags, and never invents a missing value.',
  },
  sources: {
    title: 'Sources', eyebrow: 'Provenance',
    sub: 'Source URLs, licences, boundary version, variable mapping and the bronze files keyed by SHA-256.',
  },
};

const NAV = [
  { key: 'overview', label: 'Overview', href: '#/weather/overview', icon: 'grid' },
  { key: 'explore', label: 'Explore', href: '#/weather/explore', icon: 'chart' },
  { key: 'map', label: 'Map & point', href: '#/weather/map', icon: 'map' },
  { key: 'skill', label: 'Forecast skill', href: '#/weather/skill', icon: 'pulse' },
  { key: 'analyses', label: 'Analyses', href: '#/weather/analyses', icon: 'layers' },
  { key: 'reliability', label: 'Reliability lab', href: '#/weather/reliability', icon: 'shield' },
  { key: 'agent', label: 'Ask the data', href: '#/weather/agent', icon: 'chat' },
  { key: 'sources', label: 'Sources', href: '#/weather/sources', icon: 'book' },
];

function Icon({ name }) {
  const paths = {
    grid: <><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></>,
    chart: <><path d="M4 19V5M4 19h16" /><path d="m7 15 3-4 4 3 5-7" /></>,
    map: <><path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3V6Z" /><path d="M9 3v15M15 6v15" /></>,
    pulse: <><path d="M3 12h4l2-6 4 12 2-6h6" /></>,
    layers: <><path d="m12 3-9 5 9 5 9-5-9-5Z" /><path d="m3 13 9 5 9-5" /><path d="m3 17 9 5 9-5" /></>,
    shield: <><path d="M12 3 5 6v6c0 4 3 6.5 7 9 4-2.5 7-5 7-9V6l-7-3Z" /><path d="m9 12 2 2 4-4" /></>,
    chat: <><path d="M4 5h16v11H9l-5 4V5Z" /></>,
    book: <><path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 0-3 3V4Z" /><path d="M8 4v12" /></>,
    search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>,
    collapse: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M9 4v16" /></>,
    home: <><path d="M4 11 12 4l8 7" /><path d="M6 10v10h12V10" /></>,
  };
  return (
    <svg className="sg-ico" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {paths[name] || paths.grid}
    </svg>
  );
}

export default function Weather({ tab }) {
  const activeTab = SUB_TABS.some((t) => t.key === tab) ? tab : 'overview';
  const { loading, data: meta, error } = useLoad(() => fetchCached('weatherMeta', () => api('/api/weather/meta')), []);
  const [collapsed, setCollapsed] = useState(false);
  const [region, setRegion] = useState('MH');
  const [query, setQuery] = useState('');
  const [searchOpen, setSearchOpen] = useState(false);
  const searchRef = useRef(null);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && String(e.key).toLowerCase() === 'k') {
        e.preventDefault();
        searchRef.current?.focus();
        setSearchOpen(true);
      }
      if (e.key === 'Escape') setSearchOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const results = useMemo(() => {
    if (!meta || !query.trim()) return [];
    const q = query.trim().toLowerCase();
    const regs = meta.regions
      .filter((r) => r.name.toLowerCase().includes(q) || r.region_id.toLowerCase().includes(q) || String(r.state || '').toLowerCase().includes(q))
      .slice(0, 6)
      .map((r) => ({ kind: 'region', id: r.region_id, label: r.name, sub: r.level === 'state' ? 'State' : `${r.state} district` }));
    const tabs = [
      ...NAV.filter((n) => n.label.toLowerCase().includes(q)).map((n) => ({ kind: 'tab', key: n.key, label: n.label, sub: 'SkyGrid section' })),
    ].slice(0, 4);
    return [...regs, ...tabs];
  }, [meta, query]);

  const pickResult = (r) => {
    setQuery('');
    setSearchOpen(false);
    if (r.kind === 'region') {
      setRegion(r.id);
      window.location.hash = '#/weather/overview';
    } else {
      window.location.hash = `#/weather/${r.key}`;
    }
  };

  if (loading) return <div className="sg-shell"><div className="sg-boot"><Skeleton /></div></div>;
  if (error) return <div className="sg-shell"><div className="sg-boot"><ErrorBox error={error} /></div></div>;

  const current = SUB_META[activeTab];
  const chips = [
    <>window <b>{meta.dates.lo} → {meta.dates.hi}</b> ({meta.dates.days} IST days)</>,
    <>regions <b>{meta.counts.regions}</b> ({meta.counts.states} states + {meta.counts.districts} districts)</>,
    <>forecast runs <b>{meta.counts.runs}</b></>,
    <>forecast rows <b>{meta.counts.forecast_rows.toLocaleString('en-IN')}</b></>,
    <>fingerprint <b>{meta.fingerprint}</b></>,
  ];

  return (
    <div className={`sg-shell ${collapsed ? 'sg-collapsed' : ''}`}>
      <aside className="sg-side">
        <div className="sg-brand-row">
          <a className="sg-brand" href="#/weather/overview" aria-label="SkyGrid overview">
            <span className="sg-brand-mark" aria-hidden="true">
              <svg viewBox="0 0 32 32" width="22" height="22"><path d="M5 19c2.2-5.7 5.8-8.5 10.5-8.5 3.9 0 6.4 1.8 8 5.2 1 .3 2 .8 3 1.5" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" /><path d="M7 23.5h18" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" /></svg>
            </span>
            <span className="sg-brand-word">SkyGrid</span>
          </a>
          <button className="sg-collapse" type="button" title="Collapse sidebar" aria-label="Collapse sidebar" onClick={() => setCollapsed((s) => !s)}>
            <Icon name="collapse" />
          </button>
        </div>

        <nav className="sg-nav" aria-label="SkyGrid sections">
          {NAV.map((n) => (
            <a key={n.key} href={n.href} className={activeTab === n.key ? 'on' : ''} title={n.label}>
              <Icon name={n.icon} />
              <span>{n.label}</span>
            </a>
          ))}
          <div className="sg-nav-sep" />
          <a href="/docs" target="_blank" rel="noopener" title="Open API docs (Swagger UI)">
            <Icon name="book" />
            <span>API docs</span>
          </a>
        </nav>

        <div className="sg-side-foot">
          <a className="sg-side-logo" href="#/weather/overview" title="SkyGrid overview" aria-label="SkyGrid overview">
            <svg viewBox="0 0 24 24" width="18" height="18"><path d="M3 13h4l2-6 4 12 2-6h6" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </a>
        </div>
      </aside>

      <div id="main" className="sg-main">
        <header className="sg-top">
          <div className="sg-search-wrap">
            <div className="sg-search">
              <Icon name="search" />
              <input
                ref={searchRef}
                type="text"
                value={query}
                placeholder="Search regions, tabs or metrics..."
                aria-label="Search SkyGrid"
                onFocus={() => setSearchOpen(true)}
                onChange={(e) => { setQuery(e.target.value); setSearchOpen(true); }}
                onBlur={() => setTimeout(() => setSearchOpen(false), 140)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && results.length) pickResult(results[0]);
                }}
              />
              <kbd>⌘ K</kbd>
            </div>
            {searchOpen && query.trim() && (
              <div className="sg-search-results" role="listbox">
                {results.length === 0 && <div className="sg-search-empty">No matching region or section.</div>}
                {results.map((r, i) => (
                  <button key={`${r.kind}-${r.id || r.key}-${i}`} type="button" className="sg-search-result" onMouseDown={(e) => e.preventDefault()} onClick={() => pickResult(r)}>
                    <b>{r.label}</b>
                    <span>{r.sub}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="sg-top-right">
            <a className="sg-top-link" href="#/weather/overview">SkyGrid</a>
            <a className="sg-avatar" href="#/weather/overview" title="SkyGrid overview" aria-label="SkyGrid overview">AM</a>
          </div>
        </header>

        {activeTab === 'overview' ? (
          <Overview meta={meta} region={region} setRegion={setRegion} />
        ) : (
          <div className="sg-subpage">
            <div className="sg-subhead">
              <div>
                <div className="sg-eyebrow"><span className="sg-tab-dot" /> SkyGrid · {current.eyebrow}</div>
                <h1>{current.title}</h1>
                <p>{current.sub}</p>
              </div>
              <a className="sg-btn" href="#/weather/overview">← Dashboard</a>
            </div>
            <div className="sg-chips">
              {chips.map((c, i) => <span key={i} className="chip">{c}</span>)}
              <span className="chip live">API live</span>
            </div>
            {activeTab === 'explore' && <Explore meta={meta} />}
            {activeTab === 'map' && <MapPoint meta={meta} />}
            {activeTab === 'skill' && <Skill meta={meta} />}
            {activeTab === 'analyses' && <Analyses meta={meta} />}
            {activeTab === 'reliability' && <Reliability meta={meta} />}
            {activeTab === 'agent' && <AgentTab />}
            {activeTab === 'sources' && <Sources meta={meta} />}
          </div>
        )}
      </div>

      <a className="sg-feedback" href="/docs" target="_blank" rel="noopener" title="Open API documentation">API</a>
    </div>
  );
}
