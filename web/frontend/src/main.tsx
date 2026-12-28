import '@fontsource-variable/fraunces/wght.css';
import '@fontsource-variable/archivo/wght.css';
import './styles.css';

import { createInertiaApp, router } from '@inertiajs/react';
import { createRoot } from 'react-dom/client';
import { redirectOnAuthFailure, revalidateHistoryNavigation } from './lib';
import type { ComponentType } from 'react';
import Login from './pages/Login';
import Session from './pages/Session';
import StockDetail from './pages/StockDetail';
import Unavailable from './pages/Unavailable';
import StockUnavailable from './pages/StockUnavailable';
import Sessions from './pages/Sessions';
import Reports from './pages/Reports';
import CompanyHistory from './pages/CompanyHistory';
import Compare from './pages/Compare';
import Watchlists from './pages/Watchlists';
import WatchlistDetail from './pages/WatchlistDetail';
import Status from './pages/Status';
import Coverage from './pages/Coverage';
import Query from './pages/Query';
import Jobs from './pages/Jobs';
import JobDetail from './pages/JobDetail';
import Portfolio from './pages/Portfolio';
import Backtests from './pages/Backtests';
import BacktestDetail from './pages/BacktestDetail';
import Paper from './pages/Paper';
import Intelligence from './pages/Intelligence';
import Monitoring from './pages/Monitoring';

// Protected Inertia history is encrypted and cleared on logout/401. Any
// browser back/forward navigation still revalidates against the server with a
// full reload, so an expired session cannot render cached protected state.
window.addEventListener(
  'popstate',
  (event) => {
    revalidateHistoryNavigation(event, () => window.location.reload());
  },
  true,
);

const pages: Record<string, ComponentType<any>> = {
  Login,
  Session,
  StockDetail,
  Unavailable,
  StockUnavailable,
  Sessions,
  Reports,
  CompanyHistory,
  Compare,
  Watchlists,
  WatchlistDetail,
  Status,
  Coverage,
  Query,
  Jobs,
  JobDetail,
  Portfolio,
  Backtests,
  BacktestDetail,
  Paper,
  Intelligence,
  Monitoring,
};

createInertiaApp({
  resolve: (name) => {
    const page = pages[name];
    if (!page) {
      throw new Error(`Unknown Inertia page: ${name}`);
    }
    return page;
  },
  setup({ el, App, props }) {
    if (!el) {
      throw new Error('Inertia mount point is missing');
    }
    createRoot(el).render(<App {...props} />);
  },
  progress: false,
});

router.on('httpException', (event) => {
  if (redirectOnAuthFailure(event.detail.response.status, (url) => {
    router.clearHistory();
    window.location.assign(url);
  })) {
    return false;
  }
  return undefined;
});

window.addEventListener('pageshow', (event) => {
  if (event.persisted) {
    window.location.reload();
  }
});
