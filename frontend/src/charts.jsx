import { fmt, niceTicks } from './format';
import { useWidth } from './hooks';

/** Responsive frame: measures its width and renders the chart function with that width. */
export function ChartFrame({ height = 280, children }) {
  const [ref, w] = useWidth();
  return (
    <div className="chart" ref={ref} style={{ minHeight: height }}>
      {w > 40 ? children(w) : null}
    </div>
  );
}

export function Legend({ items }) {
  return (
    <div className="chart-legend">
      {items.map((i, k) => (
        <span key={k}>
          <i className={i.dash ? 'dash' : ''} style={i.dash ? { color: i.color } : { background: i.color }} />
          {i.name}
        </span>
      ))}
    </div>
  );
}

export function Empty({ children }) {
  return <div className="chart-empty">{children}</div>;
}

export function LineChart({ width, height = 280, labels = [], series = [], unit = '', yFmt, zero = false, area = false, areaBase, empty = 'No data in this range' }) {
  const m = { l: 50, r: 16, t: 14, b: 30 };
  const pw = Math.max(10, width - m.l - m.r);
  const ph = height - m.t - m.b;
  const n = labels.length;
  const vals = series.flatMap((s) => s.values || []).filter((v) => v != null && isFinite(v));
  if (!n || !vals.length) return <Empty>{empty}</Empty>;
  let lo = Math.min(...vals);
  let hi = Math.max(...vals);
  if (zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  if (lo === hi) { const d = Math.abs(lo) * 0.05 || 1; lo -= d; hi += d; }
  const pad = (hi - lo) * 0.1;
  if (!(zero && lo === 0)) lo -= pad;
  hi += pad;
  const ticks = niceTicks(lo, hi, 4);
  const y0 = ticks[0];
  const y1 = ticks[ticks.length - 1];
  const X = (i) => m.l + (n <= 1 ? pw / 2 : (i * pw) / (n - 1));
  const Y = (v) => m.t + ph - ((v - y0) / (y1 - y0 || 1)) * ph;
  const baseY = Y(areaBase != null ? areaBase : Math.max(y0, 0));
  const stride = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(pw / 58))));
  return (
    <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} role="img" aria-label="line chart">
      {ticks.map((t, i) => (
        <g key={`t${i}`}>
          <line className="grid" x1={m.l} x2={width - m.r} y1={Y(t)} y2={Y(t)} />
          <text className="ax" x={m.l - 8} y={Y(t) + 3.5} textAnchor="end">{yFmt ? yFmt(t) : fmt(t, 1)}</text>
        </g>
      ))}
      {labels.map((lb, i) => ((i % stride === 0 || i === n - 1) ? (
        <text key={`x${i}`} className="ax" x={X(i)} y={height - 9} textAnchor="middle">{lb}</text>
      ) : null))}
      {series.map((s, si) => {
        const col = s.color || 'var(--b)';
        const pts = (s.values || []).map((v, i) => (v == null || !isFinite(v) ? null : [X(i), Y(v), v]));
        const segs = [];
        let cur = [];
        pts.forEach((p, i) => {
          if (p) cur.push([p, i]);
          else { if (cur.length) segs.push(cur); cur = []; }
        });
        if (cur.length) segs.push(cur);
        const d = segs.map((seg) => seg.map(([p], k) => `${k ? 'L' : 'M'}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(' ')).join(' ');
        return (
          <g key={`s${si}`}>
            {area && s.area !== false && segs.filter((seg) => seg.length > 1).map((seg, k) => {
              const ad = `M${seg[0][0][0].toFixed(1)} ${baseY.toFixed(1)} ${seg.map(([p]) => `L${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join(' ')} L${seg[seg.length - 1][0][0].toFixed(1)} ${baseY.toFixed(1)} Z`;
              return <path key={k} d={ad} fill={col} fillOpacity="0.10" />;
            })}
            <path d={d} fill="none" stroke={col} strokeWidth={s.width || 2.2} strokeLinecap="round" strokeLinejoin="round" strokeDasharray={s.dash || undefined} strokeOpacity={s.opacity || undefined} />
            {segs.flatMap((seg) => seg.map(([p, i]) => (
              <circle key={`p${i}`} cx={p[0].toFixed(1)} cy={p[1].toFixed(1)} r={s.points === false ? 0 : (s.dash ? 2.6 : 3.2)} fill={s.dash ? 'var(--bg2)' : col} stroke={col} strokeWidth="1.6">
                <title>{`${s.name} · ${labels[i]}: ${fmt(p[2], s.digits ?? 2)}${unit ? ` ${unit}` : ''}`}</title>
              </circle>
            )))}
          </g>
        );
      })}
    </svg>
  );
}

export function BarChart({ width, height = 290, groups = [], unit = '', yFmt, empty = 'No data in this range' }) {
  const m = { l: 50, r: 14, t: 14, b: 30 };
  const pw = Math.max(10, width - m.l - m.r);
  const ph = height - m.t - m.b;
  const k = Math.max(1, ...groups.map((g) => g.values.length));
  const vals = groups.flatMap((g) => (g.stacked ? [g.values.reduce((a, b) => a + (b.value || 0), 0)] : g.values.map((v) => v.value))).filter((v) => v != null && isFinite(v));
  if (!groups.length || !vals.length) return <Empty>{empty}</Empty>;
  let lo = Math.min(0, ...vals);
  let hi = Math.max(0, ...vals);
  if (lo === hi) hi = 1;
  const ticks = niceTicks(lo, hi, 4);
  const y0 = ticks[0];
  const y1 = ticks[ticks.length - 1];
  const Y = (v) => m.t + ph - ((v - y0) / (y1 - y0 || 1)) * ph;
  const gw = pw / groups.length;
  const inner = gw * 0.72;
  const bw = Math.max(3, (inner - (k - 1) * 2) / k);
  const stride = Math.max(1, Math.ceil(groups.length / Math.max(2, Math.floor(pw / 56))));
  return (
    <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} role="img" aria-label="bar chart">
      {ticks.map((t, i) => (
        <g key={`t${i}`}>
          <line className="grid" x1={m.l} x2={width - m.r} y1={Y(t)} y2={Y(t)} />
          <text className="ax" x={m.l - 8} y={Y(t) + 3.5} textAnchor="end">{yFmt ? yFmt(t) : fmt(t, 1)}</text>
        </g>
      ))}
      <line className="base" x1={m.l} x2={width - m.r} y1={Y(0)} y2={Y(0)} />
      {groups.map((g, gi) => {
        const gx = m.l + gi * gw + (gw - inner) / 2;
        let acc = 0;
        return (
          <g key={`g${gi}`}>
            {g.stacked
              ? g.values.map((v, vi) => {
                const val = v.value || 0;
                if (!val) return null;
                const yA = Y(acc + val);
                const yB = Y(acc);
                acc += val;
                return (
                  <rect key={vi} x={gx.toFixed(1)} y={yA.toFixed(1)} width={inner.toFixed(1)} height={Math.max(0, yB - yA).toFixed(1)} rx="2" fill={v.color || 'var(--b)'}>
                    <title>{`${g.label} · ${v.name}: ${fmt(v.value, 2)}${unit ? ` ${unit}` : ''}`}</title>
                  </rect>
                );
              })
              : g.values.map((v, vi) => {
                const val = v.value;
                if (val == null || !isFinite(val)) return null;
                const x = gx + vi * (bw + 2);
                const yTop = Y(Math.max(val, 0));
                const yBot = Y(Math.min(val, 0));
                return (
                  <rect key={vi} x={x.toFixed(1)} y={yTop.toFixed(1)} width={bw.toFixed(1)} height={Math.max(1, yBot - yTop).toFixed(1)} rx="2.5" fill={v.color || 'var(--b)'}>
                    <title>{`${g.label} · ${v.name}: ${fmt(val, 2)}${unit ? ` ${unit}` : ''}`}</title>
                  </rect>
                );
              })}
            {(gi % stride === 0 || gi === groups.length - 1) && (
              <text className="ax" x={(gx + inner / 2).toFixed(1)} y={height - 9} textAnchor="middle">{g.label}</text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

/** Horizontal ranking bars with a label column, a value column and hover hints. */
export function HBars({ width, items = [], height, unit = '', vFmt, color = 'var(--b)', labelMax = 26, empty = 'No data' }) {
  if (!items.length) return <Empty>{empty}</Empty>;
  const H = height || items.length * 25 + 16;
  const lw = Math.min(190, Math.max(92, width * 0.3));
  const right = 64;
  const top = 8;
  const rowH = (H - top - 8) / items.length;
  const pw = Math.max(20, width - lw - right - 10);
  const vals = items.map((i) => i.value).filter((v) => v != null && isFinite(v));
  const lo = Math.min(0, ...vals);
  const hi = Math.max(0, ...vals) || 1;
  const X = (v) => lw + 8 + ((v - lo) / (hi - lo || 1)) * pw;
  const zero = X(0);
  const label = (s) => {
    const t = String(s ?? '');
    return t.length > labelMax ? `${t.slice(0, labelMax - 1)}…` : t;
  };
  return (
    <svg viewBox={`0 0 ${width} ${H}`} width={width} height={H} role="img" aria-label="ranking chart">
      {items.map((it, i) => {
        const y = top + i * rowH + rowH * 0.18;
        const bh = Math.max(6, rowH * 0.62);
        const v = it.value ?? 0;
        const x1 = X(Math.min(v, 0));
        const x2 = X(Math.max(v, 0));
        return (
          <g key={i}>
            <text className="lbl" x={lw - 4} y={y + bh / 2 + 3.5} textAnchor="end">{label(it.label)}</text>
            <rect x={Math.min(zero, zero)} y={y} width={pw} height={bh} rx="4" fill="var(--surface)" opacity="0.5" />
            <rect x={x1.toFixed(1)} y={y} width={Math.max(2, x2 - x1).toFixed(1)} height={bh} rx="4" fill={it.color || color}>
              <title>{`${it.label}: ${it.hint || `${fmt(v, 2)}${unit ? ` ${unit}` : ''}`}`}</title>
            </rect>
            <text className="ax" x={width - 4} y={y + bh / 2 + 3.5} textAnchor="end">{vFmt ? vFmt(v) : `${fmt(v, 2)}${unit ? ` ${unit}` : ''}`}</text>
          </g>
        );
      })}
    </svg>
  );
}
