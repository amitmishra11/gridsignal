import { api, fetchCached } from '../api';
import { useLoad } from '../hooks';
import { ErrorBox, PageHeader, Skeleton } from '../components';
import Daily from './power/Daily';
import Analytics from './power/Analytics';
import Reliability from './power/Reliability';
import { AgentTab } from './power/Agent';
import Sources from './power/Sources';

const TABS = [
  { key: 'daily', label: 'Daily data' },
  { key: 'analytics', label: 'Analytics' },
  { key: 'reliability', label: 'Reliability lab' },
  { key: 'agent', label: 'Ask the data' },
  { key: 'sources', label: 'Sources' },
];

export default function Power({ tab }) {
  const active = TABS.some((t) => t.key === tab) ? tab : 'daily';
  const { loading, data: meta, error } = useLoad(() => fetchCached('powerMeta', () => api('/api/power/meta')), []);

  if (loading) return <Skeleton />;
  if (error) return <div className="view"><ErrorBox error={error} /></div>;

  const chips = [
    { label: <>window <b>{meta.window_start} → {meta.window_end}</b></> },
    { label: <>states <b>{meta.states.length}</b></> },
    { label: <>gold rows <b>{meta.counts.gold_rows}/{meta.counts.expected_rows}</b></> },
    { label: <>flagged <b>{meta.counts.flagged_rows}</b></> },
    { label: <>fingerprint <b>{meta.fingerprint}</b></> },
    { label: 'API live', live: true },
  ];

  return (
    <>
      <PageHeader
        eyebrow="GridPulse · Power data product"
        color="var(--a)"
        title="State power, day by day"
        sub="Electricity required, supplied and shortfall for five states from Grid-India's daily PSP reports. Each state-day keeps its source file, precision, version and quality flags."
        chips={chips}
        tabs={TABS.map((t) => ({ ...t, active: t.key === active }))}
        base="power"
      />
      {active === 'daily' && <Daily meta={meta} />}
      {active === 'analytics' && <Analytics />}
      {active === 'reliability' && <Reliability meta={meta} />}
      {active === 'agent' && <AgentTab />}
      {active === 'sources' && <Sources />}
    </>
  );
}
