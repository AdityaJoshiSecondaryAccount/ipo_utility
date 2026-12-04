import React, { useState, useEffect } from 'react';
import { DollarSign, Trash2, Check, X, RefreshCw, Edit3, Save, Loader2 } from 'lucide-react';

const MATRIX_CATEGORIES = [
  { key: 'RETAIL_KOSTAK', label: 'Retail - Kostak', category: 'Kostak', investor: 'RETAIL', hasStrike: false, hasPremTick: false },
  { key: 'RETAIL_SUBJ', label: 'Retail - Subject To', category: 'Subject To', investor: 'RETAIL', hasStrike: false, hasPremTick: true },
  { key: 'SHNI_KOSTAK', label: 'sHNI - Kostak', category: 'Kostak', investor: 'SHNI', hasStrike: false, hasPremTick: false },
  { key: 'SHNI_SUBJ', label: 'sHNI - Subject To', category: 'Subject To', investor: 'SHNI', hasStrike: false, hasPremTick: true },
  { key: 'BHNI_KOSTAK', label: 'BHNI - Kostak', category: 'Kostak', investor: 'BHNI', hasStrike: false, hasPremTick: false },
  { key: 'BHNI_SUBJ', label: 'BHNI - Subject To', category: 'Subject To', investor: 'BHNI', hasStrike: false, hasPremTick: true },
  { key: 'PREMIUM', label: 'Premium', category: 'Premium', investor: 'PREMIUM', hasStrike: false, hasPremTick: false },
  { key: 'CALL', label: 'Call Option', category: 'CALL', investor: 'OPTIONS', hasStrike: true, hasPremTick: false },
  { key: 'PUT', label: 'Put Option', category: 'PUT', investor: 'OPTIONS', hasStrike: true, hasPremTick: false },
];

const emptyMatrix = () => {
  const m = {};
  MATRIX_CATEGORIES.forEach(c => {
    m[c.key] = {
      buy_rate: '', buy_pool: '', buy_strike: '', buy_prem: false,
      sell_rate: '', sell_pool: '', sell_strike: '', sell_prem: false,
    };
  });
  return m;
};

export const RateDashboardTab = ({ brokerId, availableIpos = [] }) => {
  const [rates, setRates] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [selectedIpoId, setSelectedIpoId] = useState('');
  const [expiresAt, setExpiresAt] = useState('');
  const [matrix, setMatrix] = useState(emptyMatrix);
  const [editingId, setEditingId] = useState(null);
  const [editDraft, setEditDraft] = useState({});
  const [filterText, setFilterText] = useState('');

  useEffect(() => {
    if (!selectedIpoId && availableIpos.length > 0) {
      setSelectedIpoId(String(availableIpos[0].id));
    }
  }, [availableIpos]);

  const fetchRates = async () => {
    setLoading(true);
    try {
      const res = await fetch(`/chat-api/campaign-rates?broker_id=${brokerId || 1}`);
      if (res.ok) {
        setRates(await res.json());
      }
    } catch (err) {
      console.error('Failed to load campaign rates:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchRates();
  }, [brokerId]);

  const updateCell = (key, field, value) => {
    setMatrix(prev => ({
      ...prev,
      [key]: { ...prev[key], [field]: value }
    }));
  };

  const handleBulkSave = async () => {
    if (!selectedIpoId) {
      alert('Please select an IPO first.');
      return;
    }
    const rows = [];
    MATRIX_CATEGORIES.forEach(c => {
      const v = matrix[c.key];
      if (v.buy_rate && parseFloat(v.buy_rate) > 0) {
        const strikeOrMethod = c.hasStrike ? (v.buy_strike || null) : (c.hasPremTick && v.buy_prem ? 'Premium' : null);
        rows.push({
          order_type: 'BUY',
          order_category: c.category,
          investor_type: c.investor,
          rate: parseFloat(v.buy_rate),
          pool_qty: parseFloat(v.buy_pool || 0),
          max_bid_qty: 0,
          strike_price: strikeOrMethod,
          active: true,
        });
      }
      if (v.sell_rate && parseFloat(v.sell_rate) > 0) {
        const strikeOrMethod = c.hasStrike ? (v.sell_strike || null) : (c.hasPremTick && v.sell_prem ? 'Premium' : null);
        rows.push({
          order_type: 'SELL',
          order_category: c.category,
          investor_type: c.investor,
          rate: parseFloat(v.sell_rate),
          pool_qty: parseFloat(v.sell_pool || 0),
          max_bid_qty: 0,
          strike_price: strikeOrMethod,
          active: true,
        });
      }
    });

    if (rows.length === 0) {
      alert('Enter at least one BUY or SELL rate to save.');
      return;
    }

    const ipoObj = availableIpos.find(x => String(x.id) === String(selectedIpoId));
    setSaving(true);
    try {
      const res = await fetch('/chat-api/campaign-rates/bulk', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          broker_id: brokerId || 1,
          ipo_id: parseInt(selectedIpoId, 10),
          ipo_name: ipoObj ? ipoObj.name : undefined,
          expires_at: expiresAt || null,
          rows,
        }),
      });
      if (res.ok) {
        setMatrix(emptyMatrix());
        await fetchRates();
      } else {
        alert('Failed to save IPO rates.');
      }
    } catch (err) {
      alert('Error saving rates: ' + err.message);
    } finally {
      setSaving(false);
    }
  };

  const toggleActive = async (item) => {
    try {
      const res = await fetch(`/chat-api/campaign-rates/${item.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ active: !item.active }),
      });
      if (res.ok) {
        const updated = await res.json();
        setRates(prev => prev.map(r => (r.id === item.id ? updated : r)));
      }
    } catch (err) {
      console.error(err);
    }
  };

  const saveInlineEdit = async (id) => {
    try {
      const res = await fetch(`/chat-api/campaign-rates/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          rate: parseFloat(editDraft.rate || 0),
          pool_qty: parseFloat(editDraft.pool_qty || 0),
          strike_price: editDraft.strike_price ?? '',
        }),
      });
      if (res.ok) {
        const updated = await res.json();
        setRates(prev => prev.map(r => (r.id === id ? updated : r)));
        setEditingId(null);
      }
    } catch (err) {
      console.error(err);
    }
  };

  const deleteRate = async (id) => {
    if (!window.confirm('Delete this rate rule?')) return;
    try {
      const res = await fetch(`/chat-api/campaign-rates/${id}`, { method: 'DELETE' });
      if (res.ok) {
        setRates(prev => prev.filter(r => r.id !== id));
      }
    } catch (err) {
      console.error(err);
    }
  };

  const filteredRates = rates.filter(r =>
    !filterText ||
    (r.ipo_name || '').toLowerCase().includes(filterText.toLowerCase()) ||
    (r.order_category || '').toLowerCase().includes(filterText.toLowerCase()) ||
    (r.order_type || '').toLowerCase().includes(filterText.toLowerCase())
  );

  const inputStyle = {
    width: '100%',
    padding: '6px 8px',
    borderRadius: '6px',
    border: '1px solid #2a3942',
    backgroundColor: '#202c33',
    color: '#e9edef',
    fontSize: '12px',
    outline: 'none',
  };

  return (
    <div style={{ maxWidth: '1120px', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {/* 1. Set IPO Rates Card (Broker Tools Parity) */}
      <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', marginBottom: '18px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <div style={{ width: '38px', height: '38px', borderRadius: '10px', backgroundColor: 'rgba(0,168,132,0.15)', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#00a884' }}>
              <DollarSign size={20} />
            </div>
            <div>
              <h3 style={{ margin: 0, fontSize: '18px', fontWeight: 600, color: '#e9edef' }}>Set IPO Rates (BUY &amp; SELL Matrix)</h3>
              <p style={{ margin: '2px 0 0', fontSize: '12px', color: '#8696a0' }}>
                Configure per-IPO BUY &amp; SELL rates, available Qty, Premium flag, and strike prices. Only IPOs with active rates &amp; Qty appear to clients.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleBulkSave}
            disabled={saving}
            style={{
              background: '#00a884',
              border: 'none',
              color: '#111b21',
              borderRadius: '8px',
              padding: '9px 18px',
              cursor: saving ? 'not-allowed' : 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              fontSize: '13px',
              fontWeight: 700,
            }}
          >
            {saving ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />}
            <span>{saving ? 'Saving...' : 'Save IPO Rates'}</span>
          </button>
        </div>

        {/* IPO + Expiry Row */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px', marginBottom: '20px' }}>
          <div>
            <label style={{ display: 'block', fontSize: '12px', color: '#8696a0', marginBottom: '6px' }}>Select IPO</label>
            <select
              value={selectedIpoId}
              onChange={(e) => setSelectedIpoId(e.target.value)}
              style={{ ...inputStyle, padding: '9px 12px', fontSize: '13px' }}
            >
              {availableIpos.map(ipo => (
                <option key={ipo.id} value={ipo.id}>{ipo.name}</option>
              ))}
            </select>
          </div>
          <div>
            <label style={{ display: 'block', fontSize: '12px', color: '#8696a0', marginBottom: '6px' }}>Valid Until (Optional Expiry)</label>
            <input
              type="datetime-local"
              value={expiresAt}
              onChange={(e) => setExpiresAt(e.target.value)}
              style={{ ...inputStyle, padding: '8px 12px', fontSize: '13px' }}
            />
          </div>
        </div>

        {/* BUY / SELL Matrix Table */}
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #2a3942', color: '#8696a0', textAlign: 'left' }}>
                <th style={{ padding: '8px 6px' }}>Category</th>
                <th style={{ padding: '8px 6px', color: '#00a884' }}>BUY Rate (₹)</th>
                <th style={{ padding: '8px 6px', color: '#00a884' }}>BUY Qty</th>
                <th style={{ padding: '8px 6px', color: '#f15c6d' }}>SELL Rate (₹)</th>
                <th style={{ padding: '8px 6px', color: '#f15c6d' }}>SELL Qty</th>
                <th style={{ padding: '8px 6px' }}>Prem? / Strike</th>
              </tr>
            </thead>
            <tbody>
              {MATRIX_CATEGORIES.map(c => {
                const row = matrix[c.key];
                return (
                  <tr key={c.key} style={{ borderBottom: '1px solid #1d2930' }}>
                    <td style={{ padding: '8px 6px', fontWeight: 600, color: '#e9edef', whiteSpace: 'nowrap' }}>{c.label}</td>
                    <td style={{ padding: '6px 4px' }}><input type="number" placeholder="₹" value={row.buy_rate} onChange={e => updateCell(c.key, 'buy_rate', e.target.value)} style={inputStyle} /></td>
                    <td style={{ padding: '6px 4px' }}><input type="number" placeholder="Qty" value={row.buy_pool} onChange={e => updateCell(c.key, 'buy_pool', e.target.value)} style={inputStyle} /></td>
                    <td style={{ padding: '6px 4px' }}><input type="number" placeholder="₹" value={row.sell_rate} onChange={e => updateCell(c.key, 'sell_rate', e.target.value)} style={inputStyle} /></td>
                    <td style={{ padding: '6px 4px' }}><input type="number" placeholder="Qty" value={row.sell_pool} onChange={e => updateCell(c.key, 'sell_pool', e.target.value)} style={inputStyle} /></td>
                    <td style={{ padding: '6px 4px' }}>
                      {c.hasStrike ? (
                        <input
                          type="text"
                          placeholder="e.g. 120"
                          value={row.buy_strike}
                          onChange={e => {
                            updateCell(c.key, 'buy_strike', e.target.value);
                            updateCell(c.key, 'sell_strike', e.target.value);
                          }}
                          style={inputStyle}
                        />
                      ) : c.hasPremTick ? (
                        <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', cursor: 'pointer', color: '#d1d7db', fontSize: '12px' }}>
                          <input
                            type="checkbox"
                            checked={Boolean(row.buy_prem)}
                            onChange={e => {
                              updateCell(c.key, 'buy_prem', e.target.checked);
                              updateCell(c.key, 'sell_prem', e.target.checked);
                            }}
                          />
                          <span>Premium</span>
                        </label>
                      ) : (
                        <span style={{ color: '#54656f' }}>—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* 2. Rate Dashboard Card */}
      <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '24px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px', marginBottom: '16px' }}>
          <div>
            <h3 style={{ margin: 0, fontSize: '18px', fontWeight: 600, color: '#e9edef' }}>Rate Dashboard ({filteredRates.length})</h3>
            <p style={{ margin: '2px 0 0', fontSize: '12px', color: '#8696a0' }}>
              Live inventory of all active &amp; paused IPO rates. Toggle, edit, or delete rules anytime.
            </p>
          </div>
          <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
            <input
              type="text"
              placeholder="Filter by IPO, BUY/SELL..."
              value={filterText}
              onChange={(e) => setFilterText(e.target.value)}
              style={{ ...inputStyle, width: '220px', padding: '8px 12px' }}
            />
            <button
              type="button"
              onClick={fetchRates}
              style={{ background: '#202c33', border: '1px solid #2a3942', color: '#e9edef', borderRadius: '8px', padding: '8px 12px', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px' }}
            >
              <RefreshCw size={14} />
              <span>Refresh</span>
            </button>
          </div>
        </div>

        {loading ? (
          <div style={{ textAlign: 'center', padding: '32px', color: '#8696a0' }}>Loading rate inventory...</div>
        ) : filteredRates.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '32px', color: '#8696a0', backgroundColor: '#0b141a', borderRadius: '8px' }}>
            No per-IPO rate rules saved yet. Use the matrix above to add rates for any IPO.
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid #2a3942', color: '#8696a0', textAlign: 'left' }}>
                  <th style={{ padding: '10px 8px' }}>IPO</th>
                  <th style={{ padding: '10px 8px' }}>Side</th>
                  <th style={{ padding: '10px 8px' }}>Category</th>
                  <th style={{ padding: '10px 8px' }}>Tier</th>
                  <th style={{ padding: '10px 8px' }}>Rate</th>
                  <th style={{ padding: '10px 8px' }}>Qty</th>
                  <th style={{ padding: '10px 8px' }}>Method / Strike</th>
                  <th style={{ padding: '10px 8px' }}>Status</th>
                  <th style={{ padding: '10px 8px', textAlign: 'right' }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredRates.map(r => {
                  const isEditing = editingId === r.id;
                  return (
                    <tr key={r.id} style={{ borderBottom: '1px solid #1d2930' }}>
                      <td style={{ padding: '10px 8px', fontWeight: 600, color: '#e9edef' }}>{r.ipo_name || `IPO #${r.ipo_id}`}</td>
                      <td style={{ padding: '10px 8px' }}>
                        <span style={{
                          padding: '2px 8px', borderRadius: '4px', fontSize: '11px', fontWeight: 700,
                          backgroundColor: r.order_type === 'BUY' ? 'rgba(0,168,132,0.18)' : 'rgba(241,92,109,0.18)',
                          color: r.order_type === 'BUY' ? '#00a884' : '#f15c6d'
                        }}>
                          {r.order_type}
                        </span>
                      </td>
                      <td style={{ padding: '10px 8px', color: '#d1d7db' }}>{r.order_category}</td>
                      <td style={{ padding: '10px 8px', color: '#8696a0' }}>{r.investor_type}</td>
                      <td style={{ padding: '10px 8px', color: '#e9edef', fontWeight: 600 }}>
                        {isEditing ? <input type="number" value={editDraft.rate} onChange={e => setEditDraft({ ...editDraft, rate: e.target.value })} style={{ ...inputStyle, width: '75px' }} /> : `₹${r.rate}`}
                      </td>
                      <td style={{ padding: '10px 8px', color: '#d1d7db' }}>
                        {isEditing ? <input type="number" value={editDraft.pool_qty} onChange={e => setEditDraft({ ...editDraft, pool_qty: e.target.value })} style={{ ...inputStyle, width: '65px' }} /> : (r.pool_qty > 0 ? r.pool_qty : '∞')}
                      </td>
                      <td style={{ padding: '10px 8px', color: '#8696a0' }}>
                        {isEditing ? <input type="text" value={editDraft.strike_price || ''} onChange={e => setEditDraft({ ...editDraft, strike_price: e.target.value })} style={{ ...inputStyle, width: '80px' }} /> : (r.strike_price || '—')}
                      </td>
                      <td style={{ padding: '10px 8px' }}>
                        <button
                          type="button"
                          onClick={() => toggleActive(r)}
                          style={{
                            border: 'none', borderRadius: '12px', padding: '3px 10px', cursor: 'pointer', fontSize: '11px', fontWeight: 600,
                            backgroundColor: r.active ? 'rgba(0,168,132,0.18)' : '#202c33',
                            color: r.active ? '#00a884' : '#8696a0',
                          }}
                        >
                          {r.active ? 'Active' : 'Paused'}
                        </button>
                      </td>
                      <td style={{ padding: '10px 8px', textAlign: 'right' }}>
                        <div style={{ display: 'inline-flex', gap: '6px' }}>
                          {isEditing ? (
                            <>
                              <button type="button" onClick={() => saveInlineEdit(r.id)} style={{ background: '#00a884', border: 'none', color: '#111b21', borderRadius: '6px', padding: '5px 8px', cursor: 'pointer' }}><Check size={14} /></button>
                              <button type="button" onClick={() => setEditingId(null)} style={{ background: '#202c33', border: 'none', color: '#8696a0', borderRadius: '6px', padding: '5px 8px', cursor: 'pointer' }}><X size={14} /></button>
                            </>
                          ) : (
                            <>
                              <button
                                type="button"
                                onClick={() => {
                                  setEditingId(r.id);
                                  setEditDraft({ rate: r.rate, pool_qty: r.pool_qty, strike_price: r.strike_price || '' });
                                }}
                                style={{ background: '#202c33', border: '1px solid #2a3942', color: '#e9edef', borderRadius: '6px', padding: '5px 8px', cursor: 'pointer' }}
                              >
                                <Edit3 size={14} />
                              </button>
                              <button
                                type="button"
                                onClick={() => deleteRate(r.id)}
                                style={{ background: '#202c33', border: '1px solid #2a3942', color: '#f15c6d', borderRadius: '6px', padding: '5px 8px', cursor: 'pointer' }}
                              >
                                <Trash2 size={14} />
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
