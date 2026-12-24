import { useEffect, useState } from 'react';
import { useHashRoute } from './hooks';
import Overview from './pages/Overview';
import Power from './pages/Power';
import Weather from './pages/Weather';

export default function App() {
  const route = useHashRoute();
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || 'dark');

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('gs-theme', theme); } catch (e) { /* ignore */ }
    const m = document.querySelector('meta[name="theme-color"]');
    if (m) m.setAttribute('content', theme === 'light' ? '#f5f6fb' : '#07070d');
  }, [theme]);

  useEffect(() => { window.scrollTo(0, 0); }, [route.view, route.tab]);

  useEffect(() => {
    document.title = route.view === 'power'
      ? 'GridPulse · GridSignal'
      : route.view === 'weather'
        ? 'SkyGrid · GridSignal'
        : 'GridSignal — reliable power and weather data products';
  }, [route.view]);

  const active = route.view;

  return (
    <>
      <div className="bg" aria-hidden="true" />
      <a className="skip" href="#main">Skip to content</a>
      <header className="top">
        <div className="wrap bar">
          <a className="brand" href="#/overview" aria-label="GridSignal overview">
            <span className="logo" aria-hidden="true">
              <svg viewBox="0 0 32 32" width="22" height="22"><path d="M3 17h6l3-9 5 15 3-6h8" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </span>
            <span className="word">Grid<em>Signal</em></span>
          </a>
          <nav className="nav" aria-label="Primary">
            <a href="#/overview" className={active === 'overview' ? 'on' : ''}>Overview</a>
            <a href="#/power/daily" className={active === 'power' ? 'on' : ''}>GridPulse <span className="tagpill">Power</span></a>
            <a href="#/weather/explore" className={active === 'weather' ? 'on' : ''}>SkyGrid <span className="tagpill">Weather</span></a>
          </nav>
          <div className="actions">
            <a className="icon-btn" href="/docs" target="_blank" rel="noopener" title="Open API docs (Swagger UI)">API</a>
            <button className="icon-btn" type="button" title="Toggle dark / light theme" aria-label="Toggle colour theme" onClick={() => setTheme((t) => (t === 'light' ? 'dark' : 'light'))}>
              <svg className="i-sun" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>
              <svg className="i-moon" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M21 12.8A8.5 8.5 0 1 1 11.2 3a6.6 6.6 0 0 0 9.8 9.8z" /></svg>
            </button>
          </div>
        </div>
      </header>
      <main id="main" className="wrap">
        {active === 'power' ? <Power tab={route.tab} /> : active === 'weather' ? <Weather tab={route.tab} /> : <Overview />}
      </main>
      <footer className="foot">
        <div className="wrap foot-in">
          <span><b>GridSignal</b> — GridPulse (power) + SkyGrid (weather). Local-first: every number is served from the bundled sample warehouse.</span>
          <span className="mono">React + Vite · FastAPI · SQLite → DuckDB/Parquet</span>
        </div>
      </footer>
    </>
  );
}
