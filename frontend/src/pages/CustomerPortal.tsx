import { useEffect, useState } from 'react';
import {
  Bot,
  Bell,
  Wallet,
  CreditCard,
  Sliders,
  CheckCircle2,
  XCircle,
  ExternalLink,
  RefreshCw,
} from 'lucide-react';
import { api } from '../services/api';
import Badge from '../components/Badge';
import CustomerChatbot from '../components/CustomerChatbot';

const money = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });

export default function CustomerPortal({
  initialCustomerId,
  onCustomerChange,
}: {
  initialCustomerId: string | null;
  onCustomerChange: (id: string) => void;
}) {
  const [customers, setCustomers] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState<string>(initialCustomerId || '');
  const [profile, setProfile] = useState<any>(null);
  const [notifications, setNotifications] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [chatOpen, setChatOpen] = useState(false);

  const [prefChannel, setPrefChannel] = useState('Mobile App Push');
  const [prefHour, setPrefHour] = useState(10);
  const [optOut, setOptOut] = useState(false);
  const [savingPref, setSavingPref] = useState(false);
  const [prefSaved, setPrefSaved] = useState(false);

  useEffect(() => {
    api.customers('?limit=50').then((rows) => {
      setCustomers(rows);
      if (!selectedId && rows.length > 0) {
        setSelectedId(rows[0].customer_id);
        onCustomerChange(rows[0].customer_id);
      }
    });
  }, []);

  const loadCustomer = async (id: string) => {
    if (!id) return;
    setLoading(true);
    try {
      const [custData, notifs] = await Promise.all([
        api.customer(id),
        api.notifications(id).catch(() => []),
      ]);
      setProfile(custData);
      setNotifications(Array.isArray(notifs) ? notifs : []);
      setPrefChannel(custData.customer.preferred_channel || 'Mobile App Push');
      setPrefHour(Number(custData.customer.preferred_contact_hour ?? 10));
      setOptOut(Boolean(custData.customer.marketing_opt_out));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (selectedId) loadCustomer(selectedId);
  }, [selectedId]);

  const handleSavePreferences = async () => {
    if (!selectedId) return;
    setSavingPref(true);
    setPrefSaved(false);
    try {
      await api.updatePreferences(selectedId, {
        preferred_channel: prefChannel,
        preferred_contact_hour: prefHour,
        marketing_opt_out: optOut,
      });
      setPrefSaved(true);
      await loadCustomer(selectedId);
    } finally {
      setSavingPref(false);
    }
  };

  const handleNotificationAction = async (
    dispatchId: string,
    action: 'opened' | 'clicked' | 'dismissed'
  ) => {
    await api.interactNotification(dispatchId, action);
    if (action === 'clicked') {
      setChatOpen(true);
    }
    await loadCustomer(selectedId);
  };

  const c = profile?.customer;

  return (
    <div className="page">
      <div className="page-intro">
        <div>
          <h2>Customer Banking Portal</h2>
          <p>
            This is what the <b>Customer</b> sees: their account summary, proactive channel notifications,
            consent preferences, and the MCP-connected AI Banking Assistant.
          </p>
        </div>
        <div className="portal-account-switch">
          <label>Signed-in Customer</label>
          <select
            className="filter-select"
            value={selectedId}
            onChange={(e) => {
              setSelectedId(e.target.value);
              onCustomerChange(e.target.value);
            }}
          >
            {customers.map((row) => (
              <option key={row.customer_id} value={row.customer_id}>
                {row.customer_id} · {row.customer_segment} ({row.city})
              </option>
            ))}
          </select>
          <button className="primary" onClick={() => setChatOpen(true)} disabled={!selectedId}>
            <Bot size={16} /> Open AI Assistant
          </button>
        </div>
      </div>

      {loading || !c ? (
        <div className="loading">Loading your banking portal…</div>
      ) : (
        <>
          <div className="kpi-grid">
            <div className="kpi card">
              <div className="kpi-top">
                <div className="kpi-icon"><Wallet size={18} /></div>
                <Badge tone="blue">{c.customer_segment}</Badge>
              </div>
              <div className="kpi-value">₹{money.format(c.approx_account_balance_inr || 0)}</div>
              <div className="kpi-label">Account Balance</div>
              <div className="kpi-sub">Customer ID: {c.customer_id}</div>
            </div>

            <div className="kpi card">
              <div className="kpi-top">
                <div className="kpi-icon"><CreditCard size={18} /></div>
              </div>
              <div className="kpi-value">₹{money.format(c.monthly_income_inr || 0)}</div>
              <div className="kpi-label">Monthly Income</div>
              <div className="kpi-sub">{c.occupation} · {c.city}</div>
            </div>

            <div className="kpi card">
              <div className="kpi-top">
                <div className="kpi-icon"><Bell size={18} /></div>
                <Badge tone={notifications.filter((n) => n.status === 'Delivered').length ? 'orange' : 'green'}>
                  {notifications.filter((n) => n.status === 'Delivered').length} unread
                </Badge>
              </div>
              <div className="kpi-value">{notifications.length}</div>
              <div className="kpi-label">Proactive Messages</div>
              <div className="kpi-sub">Sent via {c.preferred_channel}</div>
            </div>

            <div className="kpi card">
              <div className="kpi-top">
                <div className="kpi-icon"><Sliders size={18} /></div>
                <Badge tone={c.marketing_opt_out ? 'red' : 'green'}>
                  {c.marketing_opt_out ? 'Opted Out' : 'Eligible'}
                </Badge>
              </div>
              <div className="kpi-value">{c.preferred_contact_hour}:00</div>
              <div className="kpi-label">Preferred Contact Hour</div>
              <div className="kpi-sub">Products: {c.existing_products || 'Standard'}</div>
            </div>
          </div>

          <div className="grid-2">
            <div className="card module-content">
              <div className="card-head">
                <div>
                  <h3>Proactive Notifications Inbox</h3>
                  <p>Personalized messages delivered by the multi-agent pipeline to your preferred channel.</p>
                </div>
                <button className="secondary" onClick={() => loadCustomer(selectedId)}>
                  <RefreshCw size={13} /> Refresh
                </button>
              </div>

              {notifications.length === 0 ? (
                <div className="empty-small">
                  No proactive notifications yet. Run the AI Pipeline on <b>{selectedId}</b> from the Admin Console to trigger a live channel dispatch.
                </div>
              ) : (
                <div className="notif-list">
                  {notifications.map((n) => (
                    <div key={n.dispatch_id} className={`notif-card status-${n.status.toLowerCase()}`}>
                      <div className="notif-head">
                        <div>
                          <Badge tone="blue">{n.channel}</Badge>
                          <Badge tone={n.priority === 'HIGH' ? 'red' : 'yellow'}>{n.priority}</Badge>
                          <Badge tone={n.status === 'Delivered' ? 'green' : 'purple'}>{n.status}</Badge>
                        </div>
                        <small>{String(n.created_at || '').replace('T', ' ').slice(0, 16)}</small>
                      </div>
                      <h4>{n.title}</h4>
                      <p>{n.message}</p>
                      <div className="notif-actions">
                        <button
                          className="primary"
                          onClick={() => handleNotificationAction(n.dispatch_id, 'clicked')}
                        >
                          <ExternalLink size={13} /> Discuss with AI
                        </button>
                        {n.status === 'Delivered' && (
                          <button
                            className="secondary"
                            onClick={() => handleNotificationAction(n.dispatch_id, 'opened')}
                          >
                            <CheckCircle2 size={13} /> Mark Read
                          </button>
                        )}
                        {n.status !== 'Dismissed' && (
                          <button
                            className="secondary"
                            onClick={() => handleNotificationAction(n.dispatch_id, 'dismissed')}
                          >
                            <XCircle size={13} /> Dismiss
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="card module-content">
              <div className="card-head">
                <div>
                  <h3>Channel & Consent Preferences</h3>
                  <p>Changes here immediately govern the Suppression & Channel Agents.</p>
                </div>
              </div>
              <div className="pref-form">
                <label>
                  <span>Preferred Communication Channel</span>
                  <select
                    className="filter-select"
                    value={prefChannel}
                    onChange={(e) => setPrefChannel(e.target.value)}
                  >
                    <option value="Mobile App Push">Mobile App Push</option>
                    <option value="Email">Email</option>
                    <option value="SMS">SMS</option>
                    <option value="WhatsApp">WhatsApp</option>
                  </select>
                </label>

                <label>
                  <span>Preferred Contact Hour (0–23)</span>
                  <input
                    type="number"
                    min={0}
                    max={23}
                    className="filter-select"
                    value={prefHour}
                    onChange={(e) => setPrefHour(Number(e.target.value))}
                  />
                </label>

                <label className="pref-checkbox">
                  <input
                    type="checkbox"
                    checked={optOut}
                    onChange={(e) => setOptOut(e.target.checked)}
                  />
                  <span>Opt out of proactive marketing recommendations</span>
                </label>

                <div className="pref-actions">
                  <button className="primary" onClick={handleSavePreferences} disabled={savingPref}>
                    {savingPref ? 'Saving…' : 'Save Preferences'}
                  </button>
                  {prefSaved && <Badge tone="green">Saved to SQLite</Badge>}
                </div>
              </div>

              <div className="card-head" style={{ marginTop: 22 }}>
                <div>
                  <h3>Recent Transactions</h3>
                  <p>Your latest account activity (also accessible by the AI Assistant via MCP).</p>
                </div>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Merchant</th>
                      <th>Type</th>
                      <th>Amount</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(profile.transactions || []).slice(0, 6).map((t: any) => (
                      <tr key={t.transaction_id}>
                        <td>{String(t.transaction_datetime).slice(0, 10)}</td>
                        <td>{t.merchant_label || t.merchant_category}</td>
                        <td>{t.transaction_type}</td>
                        <td>₹{money.format(t.amount_inr || 0)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}

      {chatOpen && selectedId && (
        <CustomerChatbot customerId={selectedId} onClose={() => setChatOpen(false)} />
      )}
    </div>
  );
}
