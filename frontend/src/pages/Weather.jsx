import { api, fetchCached } from '../api';
import { useLoad } from '../hooks';
import { ErrorBox, PageHeader, Skeleton } from '../components';
import Explore from './weather/Explore';
import MapPoint from './weather/MapPoint';
import Skill from './weather/Skill';
import Analyses from './weather/Analyses';
import Reliability from './weather/Reliability';
import { AgentTab } from './weather/Agent';
import Sources from './weather/Sources';

const TABS = [
  { key: 'explore', label: 'Explore' },
  { key: 'map', label: 'Map & point' },
  { key: 'skill', label: 'Forecast skill' },
  { key: 'analyses', label: 'Analyses' },
  { key: 'reliability', label: 'Reliability lab' },
  { key: 'agent', label: 'Ask the data' },
  { key: 'sources', label: 'Sources' },
];

export default function Weather({ tab }) {
  const active = TABS.some((t) => t.key === tab) ? tab : 'explore';
  const { loading, data: meta, error } = useLoad(() => fetchCached('weatherMeta', () => api('/api/weather/meta')), []);

  if (loading) return <Skeleton />;
  if (error) return <div className="view"><ErrorBox error={error} /></div>;

  const chips = [
    { label: <>window <b>{meta.dates.lo} → {meta.dates.hi}</b> ({meta.dates.days} IST days)</> },
    { label: <>regions <b>{meta.counts.regions}</b> ({meta.counts.states} states + {meta.counts.districts} districts)</> },
    { label: <>forecast runs <b>{meta.counts.runs}</b></> },
    { label: <>forecast rows <b>{meta.counts.forecast_rows.toLocaleString('en-IN')}</b></> },
    { label: <>fingerprint <b>{meta.fingerprint}</b></> },
    { label: 'API live', live: true },
  ];

  return (
    <>
      <PageHeader
        eyebrow="SkyGrid · Weather data product"
        color="var(--b)"
        title="Weather for every district and any point"
        sub="Hourly weather for four states, 21 districts and any point from ERA5 reanalysis and nine ECMWF IFS runs. Every forecast vintage is kept; as-of replay shows what was known at the time."
        chips={chips}
        tabs={TABS.map((t) => ({ ...t, active: t.key === active }))}
        base="weather"
      />
      {active === 'explore' && <Explore meta={meta} />}
      {active === 'map' && <MapPoint meta={meta} />}
      {active === 'skill' && <Skill meta={meta} />}
      {active === 'analyses' && <Analyses meta={meta} />}
      {active === 'reliability' && <Reliability meta={meta} />}
      {active === 'agent' && <AgentTab />}
      {active === 'sources' && <Sources meta={meta} />}
    </>
  );
}
