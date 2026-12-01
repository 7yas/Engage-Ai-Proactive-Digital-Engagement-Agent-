import { useState, type ReactNode } from 'react';
import Sidebar from './components/Sidebar';
import Topbar from './components/Topbar';
import Dashboard from './pages/Dashboard';
import Customers from './pages/Customers';
import CustomerProfile from './pages/CustomerProfile';
import CustomerPortal from './pages/CustomerPortal';
import Pipeline from './pages/Pipeline';
import Generic from './pages/Generic';

const titles: Record<string, string> = {
  dashboard: 'Executive Dashboard',
  customers: 'Customer Explorer',
  signals: 'Signal Detection',
  behavior: 'Behavior Analysis',
  pipeline: 'Agent Pipeline',
  decision: 'Decision Center',
  actions: 'Next Best Actions',
  message: 'Message Studio',
  channels: 'Channel Optimization',
  dispatches: 'Channel Dispatches',
  guardrails: 'Guardrails & Safety',
  suppression: 'Suppression & Consent',
  escalations: 'Escalation Center',
  audit: 'Audit Logs',
  analytics: 'Engagement Analytics',
  learning: 'Channel Learning',
  dataset: 'Dataset',
  ai: 'AI Configuration',
};

export default function App() {
  const [mode, setMode] = useState<'admin' | 'customer'>('admin');
  const [page, setPage] = useState('dashboard');
  const [customer, setCustomer] = useState<string | null>(null);
  const [result, setResult] = useState<any>(null);

  const selectCustomer = (id: string) => {
    setCustomer(id);
    setPage('customers');
  };

  const navigate = (nextPage: string) => {
    setMode('admin');
    setPage(nextPage);
  };

  let content: ReactNode;

  if (mode === 'customer') {
    content = (
      <CustomerPortal
        initialCustomerId={customer}
        onCustomerChange={setCustomer}
      />
    );
  } else if (customer && page === 'customers') {
    content = (
      <CustomerProfile
        id={customer}
        back={() => setCustomer(null)}
        onPipeline={(pipelineResult) => {
          setResult(pipelineResult);
          setPage('pipeline');
        }}
      />
    );
  } else if (page === 'dashboard') {
    content = <Dashboard onCustomer={selectCustomer} />;
  } else if (page === 'customers') {
    content = <Customers onSelect={selectCustomer} />;
  } else if (page === 'pipeline') {
    content = (
      <Pipeline
        customerId={customer}
        onCustomerChange={setCustomer}
        result={result}
        setResult={setResult}
      />
    );
  } else {
    content = <Generic type={page} customerId={customer} pipelineResult={result} />;
  }

  return (
    <div className="app">
      {mode === 'admin' && <Sidebar page={page} setPage={navigate} />}
      <main className={mode === 'customer' ? 'full-width' : ''}>
        <Topbar
          title={mode === 'customer' ? 'Customer Banking Portal' : titles[page] || 'Engagement Intelligence'}
          mode={mode}
          setMode={setMode}
        />
        {content}
      </main>
    </div>
  );
}
