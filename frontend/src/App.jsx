import { useEffect, useState } from 'react';
import { useHashRoute } from './hooks';
import Weather from './pages/Weather';

export default function App() {
  const route = useHashRoute();
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || 'dark');
  const tab = route.view === 'weather' && route.tab ? route.tab : 'overview';

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('skygrid-theme', theme); } catch (e) { /* ignore */ }
    const m = document.querySelector('meta[name="theme-color"]');
    if (m) m.setAttribute('content', theme === 'light' ? '#f5f6fb' : '#07070d');
  }, [theme]);

  useEffect(() => { window.scrollTo(0, 0); }, [route.view, route.tab]);

  useEffect(() => {
    document.title = tab === 'overview'
      ? 'SkyGrid — hourly weather you can trace and trust'
      : `SkyGrid · ${tab.charAt(0).toUpperCase()}${tab.slice(1)}`;
  }, [tab]);

  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <Weather tab={tab} />
    </>
  );
}
