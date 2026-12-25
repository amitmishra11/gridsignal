import { Callout, Chat, Table } from '../../components';
import { POWER_LABELS, fmt, srcLabel } from '../../format';
import { Flags } from '../../components';

const SUGGESTED = [
  'Which state had the highest average shortfall?',
  "What was Gujarat's energy met on 20 Nov 2025?",
  'Compare total energy met across states',
  'Which days had a shortfall?',
  'Total energy required in Maharashtra from 17 to 20 Nov',
  'Which state had the highest peak demand?',
];

const INTRO = `Ask about the gold table in plain English. Examples:
· What was the energy required in Goa on 21 Nov 2025?
· Compare total energy met across states
· Which state had the highest average shortfall?

The agent is deterministic and rule-based: it reads gold_state_daily only, shows the rows it used with their quality flags, and never invents a value for a missing day.`;

function PowerRows({ res }) {
  const rows = res.rows || [];
  if (!rows.length) return null;
  return (
    <div className="sub-block">
      <div className="section-label">Rows used ({rows.length})</div>
      <Table
        scroll={rows.length > 8}
        cols={[
          { label: 'State', k: 'state' },
          { label: 'Date', k: 'date' },
          { label: 'Metric', k: 'metric', fmt: (v) => POWER_LABELS[v] || v },
          { label: 'Value', k: 'value', cls: 'num', fmt: (v) => fmt(v, 2) },
          { label: 'Source', k: 'source_type', fmt: (v) => srcLabel(v) },
          { label: 'Quality', k: 'quality_flag', render: (r) => <Flags value={r.quality_flag} /> },
        ]}
        rows={rows}
      />
    </div>
  );
}

export function AgentTab() {
  return (
    <div className="view">
      <div className="g2">
        <div className="card">
          <div className="card-head">
            <div>
              <h3>Ask the gold table</h3>
              <p className="card-sub">Rule-based and deterministic: no LLM, no API key. Every answer lists the rows used and their quality flags.</p>
            </div>
            <span className="chip">GET /api/power/ask?q=…</span>
          </div>
          <Chat endpoint="/api/power/ask" suggestions={SUGGESTED} intro={INTRO} renderRows={(res) => <PowerRows res={res} />} />
        </div>
        <div className="card">
          <h3>What the agent can answer</h3>
          <ul className="clean mt">
            <li><b>Single values:</b> a state, a date and a metric ({Object.values(POWER_LABELS).join(', ')}).</li>
            <li><b>Date ranges:</b> &quot;from 17 to 20 Nov&quot; or &quot;17-20 November 2025&quot;, combined with totals or averages.</li>
            <li><b>Rankings:</b> which state had the highest or lowest value, or the highest average or total across states.</li>
            <li><b>Shortfall days:</b> &quot;Which days had a shortfall?&quot; returns the days with reported shortage above zero, or says that every state-day reports 0.0 MU.</li>
            <li><b>Missing data:</b> it names MISSING state-days instead of guessing a number.</li>
          </ul>
          <div className="mt">
            <Callout>
              <b>Standing caveat shown on every answer.</b> Energy required is derived (met + shortage). Reported shortage
              is 0.0 MU on all 35 state-days in this window, so energy required is a lower bound on unmet demand.
            </Callout>
          </div>
          <div className="mt">
            <Callout tone="pink">
              <b>Swap in an LLM if you want.</b> The parser is deliberately small and testable. An LLM tool call can use
              the same <span className="mono small">respond()</span> function as its tool and get the same structured rows,
              flags and caveats back.
            </Callout>
          </div>
        </div>
      </div>
    </div>
  );
}
