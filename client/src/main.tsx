// The Schnaps site's client: the lobby at /, a table at /table/<id>, and
// the admin's all-cards view of a table at /watch/<id>.

import {type JSX, StrictMode, useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';

import './gui/styles/tokens.css';
import './gui/styles/base.css';
import './site.css';

import {Lobby} from './lobby/lobby.tsx';
import {TablePage} from './table/table_page.tsx';

function App(): JSX.Element {
  const [path, setPath] = useState(location.pathname);
  useEffect(() => {
    const onPop = () => setPath(location.pathname);
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);
  const go = (to: string) => {
    history.pushState(null, '', to);
    setPath(to);
  };
  const match = /^\/(table|watch)\/([\w-]+)$/.exec(path);
  if (match?.[2]) {
    const watch = match[1] === 'watch';
    return (
      <TablePage key={`${match[1]}/${match[2]}`} tableId={match[2]} go={go} watch={watch} />
    );
  }
  return <Lobby go={go} />;
}

// The service worker (public/sw.js) that makes the site an installable app;
// not under `npm run dev`, whose files change all the time.
if ('serviceWorker' in navigator && !import.meta.env.DEV) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch((error: unknown) => {
      console.warn('service worker not registered', error);
    });
  });
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
