import { useEffect, useRef, useState } from 'react';
import { api } from './api';
import { flagClass } from './format';

export function Kpi({ k, v, s }) {
  return (
    <div className="kpi">
      <span className="k">{k}</span>
      <span className="v">{v}</span>
      {s ? <span className="s">{s}</span> : null}
    </div>
  );
}

export function Mini({ k, v, s }) {
  return (
    <div className="mini">
      <span className="k">{k}</span>
      <div className="v">{v}</div>
      {s ? <div className="s">{s}</div> : null}
    </div>
  );
}

export function Callout({ tone = '', children }) {
  return <div className={`callout ${tone}`}>{children}</div>;
}

export function Flag({ value }) {
  const f = String(value || 'OK');
  return <span className={`flag ${flagClass(f)}`}>{f}</span>;
}

export function Flags({ value }) {
  return (
    <>
      {String(value || 'OK').split('|').map((f, i) => (
        <span key={i}>
          {i > 0 ? ' ' : ''}
          <span className={`flag ${flagClass(f)}`}>{f}</span>
        </span>
      ))}
    </>
  );
}

export function Chip({ children, live = false, mono = true }) {
  return <span className={`chip ${live ? 'live' : ''}`}>{children}</span>;
}

export function Skeleton() {
  return (
    <div className="view">
      <div className="skeleton-wrap" style={{ padding: 0 }}>
        <div className="skeleton h1" />
        <div className="skeleton" />
        <div className="skeleton short" />
      </div>
    </div>
  );
}

export function ErrorBox({ error }) {
  return (
    <div className="err-box" role="alert">
      <b>Could not load this view.</b>
      <br />
      {String(error && error.message ? error.message : error)}
    </div>
  );
}

export function Table({ cols, rows, rowProps, scroll = false, className = '' }) {
  return (
    <div className={`tbl-wrap ${scroll ? 'tbl-scroll' : ''} ${className}`}>
      <table className="tbl">
        <thead>
          <tr>{cols.map((c, i) => <th key={i} className={c.cls || ''}>{c.label}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, ri) => {
            const attrs = (rowProps && rowProps(r, ri)) || {};
            const { className: rc = '', ...rest } = attrs;
            return (
              <tr key={ri} className={rc} {...rest}>
                {cols.map((c, ci) => {
                  let v;
                  if (c.render) v = c.render(r, ri);
                  else if (c.fmt) v = c.fmt(r[c.k], r, ri);
                  else v = r[c.k] ?? '—';
                  return <td key={ci} className={c.cls || ''}>{v}</td>;
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function PageHeader({ eyebrow, color = 'var(--b)', title, sub, chips = [], tabs = [], base = '' }) {
  return (
    <header className="page-head">
      <div className="eyebrow">
        <span className="dot" style={{ background: color, boxShadow: `0 0 12px ${color}` }} />
        {eyebrow}
      </div>
      <h1>{title}</h1>
      <p className="sub">{sub}</p>
      {chips.length > 0 && (
        <div className="chips">
          {chips.map((c, i) => <Chip key={i} live={c.live}>{c.label}</Chip>)}
        </div>
      )}
      {tabs.length > 0 && (
        <nav className="tabs" aria-label="Sections">
          {tabs.map((t) => (
            <a key={t.key} href={`#/${base}/${t.key}`} className={t.active ? 'on' : ''}>{t.label}</a>
          ))}
        </nav>
      )}
    </header>
  );
}

export function Modal({ onClose, children }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = prev;
    };
  }, [onClose]);
  return (
    <div className="modal" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal-card" role="dialog" aria-modal="true">
        <button className="modal-x" type="button" aria-label="Close" onClick={onClose}>✕</button>
        {children}
      </div>
    </div>
  );
}

export function StatPills({ items = [] }) {
  return (
    <div className="stats-line">
      {items.map(([k, v], i) => (
        <span className="stat-pill" key={i}>
          {k} <b>{v}</b>
        </span>
      ))}
    </div>
  );
}

export function StepCard({ step, children }) {
  return (
    <div className="step">
      <div className="step-head">
        <span className="step-num">{step.step}</span>
        <h4>{step.title}</h4>
        {step.badge ? <span className="badge-new">{step.badge}</span> : null}
      </div>
      <p>{step.detail}</p>
      <StatPills items={Object.entries(step.stats || {}).map(([k, v]) => [k.replace(/_/g, ' '), String(v)])} />
      {children}
    </div>
  );
}

/** Rule-based Q&A chat panel. renderRows(res) returns the "rows used" block for a response. */
export function Chat({ endpoint, suggestions = [], intro, renderRows, who = 'GridSignal agent · rule-based' }) {
  const [msgs, setMsgs] = useState([{ who: 'bot', intro: true, text: intro }]);
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const logRef = useRef(null);

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [msgs]);

  const ask = async (text) => {
    const question = String(text ?? q).trim();
    if (!question || busy) return;
    setQ('');
    setBusy(true);
    setMsgs((m) => [...m, { who: 'user', text: question }, { who: 'bot', pending: true }]);
    try {
      const res = await api(endpoint, { q: question });
      setMsgs((m) => { const c = [...m]; c[c.length - 1] = { who: 'bot', res }; return c; });
    } catch (e) {
      setMsgs((m) => { const c = [...m]; c[c.length - 1] = { who: 'bot', error: e.message }; return c; });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="chat">
      <div className="chat-log" ref={logRef}>
        {msgs.map((m, i) => (m.who === 'user' ? (
          <div className="msg user" key={i}>
            <span className="who">You</span>
            <div className="bubble">{m.text}</div>
          </div>
        ) : (
          <div className="msg bot" key={i}>
            <span className="who">{who}</span>
            <div className="bubble">
              {m.pending && <span className="typing"><i /><i /><i /></span>}
              {m.error && <div className="err-box">{m.error}</div>}
              {m.intro && <pre className="ans">{m.text}</pre>}
              {m.res && (
                <>
                  <pre className="ans">{m.res.answer}</pre>
                  {m.res.flags && m.res.flags.length > 0 && (
                    <div className="sub-block">
                      <div className="section-label">Flags on rows used</div>
                      <div className="chips">
                        {m.res.flags.map((f, k) => (
                          <span key={k} className={`flag ${flagClass(f.flag)}`}>
                            {f.flag}{f.state ? ` · ${f.state} ${f.date}` : (f.rows ? ` ×${f.rows}` : '')}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                  {renderRows ? renderRows(m.res) : null}
                </>
              )}
            </div>
          </div>
        )))}
      </div>
      <div className="suggestions">
        {suggestions.map((s, i) => <button key={i} type="button" onClick={() => ask(s)}>{s}</button>)}
      </div>
      <form className="chat-form" onSubmit={(e) => { e.preventDefault(); ask(); }}>
        <input type="text" placeholder="Ask a question about the curated data…" aria-label="Your question" value={q} onChange={(e) => setQ(e.target.value)} disabled={busy} />
        <button className="btn primary" type="submit" disabled={busy || !q.trim()}>Ask →</button>
      </form>
    </div>
  );
}

/** Definition list helper: items = [[term, valueNode], ...] */
export function Kv({ items }) {
  return (
    <dl className="kv">
      {items.filter(([, v]) => v !== null && v !== undefined && v !== '').map(([k, v], i) => (
        <div key={i} style={{ display: 'contents' }}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}
