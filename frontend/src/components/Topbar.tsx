import { useEffect, useState } from 'react';
import { Bell, Search, Sparkles, Shield, UserCheck } from 'lucide-react';
import { api } from '../services/api';

export default function Topbar({
  title,
  mode,
  setMode,
}: {
  title: string;
  mode: 'admin' | 'customer';
  setMode: (m: 'admin' | 'customer') => void;
}) {
  const [ai, setAi] = useState<any>(null);

  useEffect(() => {
    api.aiStatus().then(setAi).catch(() => setAi(null));
  }, []);

  return (
    <header className="topbar">
      <div>
        <div className="eyebrow">
          {mode === 'admin' ? 'ADMIN CONSOLE · PROACTIVE DIGITAL ENGAGEMENT' : 'CUSTOMER PORTAL · SELF-SERVICE BANKING'}
        </div>
        <h1>{title}</h1>
      </div>
      <div className="top-actions">
        <div className="mode-switcher" role="group" aria-label="Portal mode">
          <button
            type="button"
            className={mode === 'admin' ? 'active' : ''}
            onClick={() => setMode('admin')}
          >
            <Shield size={13} /> Admin Side
          </button>
          <button
            type="button"
            className={mode === 'customer' ? 'active' : ''}
            onClick={() => setMode('customer')}
          >
            <UserCheck size={13} /> Customer Side
          </button>
        </div>
        <div className="ai-pill">
          <span className="pulse" />
          <Sparkles size={15} />
          {ai?.configured ? `Groq · ${ai.model}` : 'Rules fallback'}
        </div>
        <div className="search-mini"><Search size={16} /><span>Search</span><kbd>⌘ K</kbd></div>
        <button className="icon-btn"><Bell size={18} /></button>
        <div className="avatar">{mode === 'admin' ? 'AD' : 'CU'}</div>
      </div>
    </header>
  );
}
