export const nf = (v, d = 1) => (v == null || !isFinite(v) ? '—' : Number(v).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }));
export const fmt = (v, d = 2) => (v == null || !isFinite(v) ? '—' : Number(v).toFixed(d));
export const int = (v) => (v == null || !isFinite(v) ? '—' : Number(v).toLocaleString('en-IN'));

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export const dateShort = (s) => (!s ? '—' : `${s.slice(8, 10)} ${MONTHS[+s.slice(5, 7) - 1]}`);
export const tsShort = (s) => (!s ? '—' : String(s).slice(0, 16).replace('T', ' '));
export const addDays = (iso, n) => {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};

export function niceTicks(min, max, count = 4) {
  if (!isFinite(min) || !isFinite(max)) return [0, 1];
  if (min === max) {
    const d = Math.abs(min) > 0 ? Math.abs(min) * 0.05 : 1;
    min -= d;
    max += d;
  }
  const raw = (max - min) / count;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const norm = raw / mag;
  let step;
  if (norm <= 1) step = 1;
  else if (norm <= 2) step = 2;
  else if (norm <= 2.5) step = 2.5;
  else if (norm <= 5) step = 5;
  else step = 10;
  step *= mag;
  const lo = Math.floor(min / step) * step;
  const hi = Math.ceil(max / step) * step;
  const ticks = [];
  for (let v = lo; v <= hi + step * 0.001; v += step) ticks.push(+v.toFixed(10));
  return ticks;
}

export const flagClass = (f) => {
  const s = String(f || 'OK');
  if (/MISSING|ERROR/.test(s)) return 'bad';
  if (/REVISED|SOURCE_DISAGREE|CORRECTION|PRELIMINARY/.test(s)) return 'pink';
  if (s === 'OK') return 'ok';
  return 'warn';
};

export const PALETTE = ['var(--a)', 'var(--b)', 'var(--c)', 'var(--e)', 'var(--d)', '#f59e0b'];

export const POWER_LABELS = {
  energy_met_mu: 'Energy met (MU)',
  energy_required_mu: 'Energy required (MU)',
  energy_shortage_mu: 'Energy shortage (MU)',
  max_demand_met_mw: 'Max demand met (MW)',
};

export const srcLabel = (s) => String(s || '—').replace('GRIDINDIA_PSP_', '');
export const titleCase = (s) => String(s || '').replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
export const pct = (v, d = 1) => (v == null || !isFinite(v) ? '—' : `${Number(v).toFixed(d)}%`);

export const changeTone = (t) => {
  if (/CORRECTION/.test(t)) return 'pink';
  if (/LATE_ARRIVAL/.test(t)) return 'warn';
  if (/SOURCE_UPGRADE/.test(t)) return 'ok';
  if (/INSERT/.test(t)) return 'ok';
  return '';
};
