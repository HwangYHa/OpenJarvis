// Must stay the first import: fills in crypto.randomUUID before any module uses it.
import './lib/polyfills';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router';
import { ErrorBoundary } from './components/ErrorBoundary';
import { SecurityApprovalsButton } from './components/ApprovalBell';
import { SecureApprovalPanel } from './components/SecureApprovalPanel';
import { Toaster } from './components/ui/sonner';
import App from './App';
import { initApiBase, isTauri } from './lib/api';
import { initAnalytics } from './lib/analytics';
import { isSecurityApprovalWindow } from './lib/approval-bridge';
import './index.css';

function applyTheme() {
  try {
    const raw = localStorage.getItem('openjarvis-settings');
    const settings = raw ? JSON.parse(raw) : {};
    const theme = settings.theme || 'system';
    if (theme === 'dark') {
      document.documentElement.classList.add('dark');
      document.documentElement.classList.remove('light');
    } else if (theme === 'light') {
      document.documentElement.classList.add('light');
      document.documentElement.classList.remove('dark');
    }
  } catch { /* use system default */ }
}

applyTheme();

const root = createRoot(document.getElementById('root')!);
if (isTauri() && isSecurityApprovalWindow()) {
  // This WebView uses only approval IPC. It needs neither the chat API base
  // nor the main application's setup, routing, or analytics initialization.
  root.render(
    <StrictMode>
      <ErrorBoundary>
        <SecureApprovalPanel />
      </ErrorBoundary>
    </StrictMode>,
  );
} else {
  if (isTauri()) {
    root.render(
      <header className="flex items-center justify-end gap-3 p-3">
        <span role="status" className="text-sm opacity-70">Connecting to Desktop…</span>
        <SecurityApprovalsButton />
        <Toaster position="bottom-right" />
      </header>,
    );
  }

  // Resolve the backend address before mounting any Chat API callers.
  void initApiBase().finally(() => {
    void initAnalytics();
    root.render(
      <StrictMode>
        <ErrorBoundary>
          <BrowserRouter>
            <App />
          </BrowserRouter>
        </ErrorBoundary>
      </StrictMode>,
    );
  });
}
