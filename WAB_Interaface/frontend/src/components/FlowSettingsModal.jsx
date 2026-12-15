import React, { useState, useEffect } from 'react';
import { X, Sliders, Check, Loader2, Save, Send } from 'lucide-react';

export const FlowSettingsModal = ({ isOpen, onClose }) => {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);

  // Configuration state
  const [brokerRoutingMode, setBrokerRoutingMode] = useState('selected_broker');
  const [selectedBrokerId, setSelectedBrokerId] = useState(1);
  const [allowedSides, setAllowedSides] = useState('BUY');
  const [pricingMode, setPricingMode] = useState('OPEN');
  const [isRateEditable, setIsRateEditable] = useState(true);
  const [selectedIpoIds, setSelectedIpoIds] = useState([]);
  const [fixedRates, setFixedRates] = useState({
    retail_kostak: '',
    retail_subject_to: '',
    shni_kostak: '',
    shni_subject_to: '',
    bhni_kostak: '',
    bhni_subject_to: ''
  });

  // Dynamic dropdown lists from server
  const [brokers, setBrokers] = useState([]);
  const [availableIpos, setAvailableIpos] = useState([]);

  // Fetch initial settings from server
  useEffect(() => {
    if (!isOpen) return;

    async function fetchConfig() {
      setLoading(true);
      try {
        const res = await fetch('/chat-api/flow-config');
        if (res.ok) {
          const data = await res.json();
          setBrokerRoutingMode(data.broker_routing_mode || 'selected_broker');
          setSelectedBrokerId(data.selected_broker_id || 1);
          setAllowedSides(data.allowed_sides || 'BUY');
          setPricingMode(data.pricing_mode || 'OPEN');
          setIsRateEditable(data.is_rate_editable !== false);
          setSelectedIpoIds(data.selected_ipo_ids || []);
          setFixedRates({
            retail_kostak: data.fixed_rates?.retail_kostak ?? '',
            retail_subject_to: data.fixed_rates?.retail_subject_to ?? '',
            shni_kostak: data.fixed_rates?.shni_kostak ?? '',
            shni_subject_to: data.fixed_rates?.shni_subject_to ?? '',
            bhni_kostak: data.fixed_rates?.bhni_kostak ?? '',
            bhni_subject_to: data.fixed_rates?.bhni_subject_to ?? ''
          });
          setBrokers(data.brokers || []);
          setAvailableIpos(data.available_ipos || []);
        }
      } catch (err) {
        console.error("Failed to load WhatsApp Flow configuration:", err);
      } finally {
        setLoading(false);
      }
    }

    fetchConfig();
  }, [isOpen]);

  // When broker changes, reload their active IPOs
  const handleBrokerChange = async (newBrokerId) => {
    const bId = parseInt(newBrokerId, 10);
    setSelectedBrokerId(bId);
    try {
      const res = await fetch(`/chat-api/ipos?broker_id=${bId}`);
      if (res.ok) {
        const ipoList = await res.json();
        setAvailableIpos(ipoList);
      }
    } catch (err) {
      console.warn("Failed to reload IPOs for broker:", err);
    }
  };

  // Toggle IPO selection
  const toggleIpo = (id) => {
    setSelectedIpoIds(prev => 
      prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]
    );
  };

  const selectAllIpos = () => {
    setSelectedIpoIds(availableIpos.map(x => x.id));
  };

  const clearIpoSelection = () => {
    setSelectedIpoIds([]);
  };

  // Save handler
  const handleSave = async () => {
    setSaving(true);
    setSaveSuccess(false);
    try {
      const payload = {
        broker_routing_mode: brokerRoutingMode,
        selected_broker_id: selectedBrokerId,
        allowed_sides: allowedSides,
        selected_ipo_ids: selectedIpoIds,
        pricing_mode: pricingMode,
        is_rate_editable: pricingMode === 'OPEN',
        fixed_rates: fixedRates,
        updated_by: 'admin'
      };

      const res = await fetch('/chat-api/flow-config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      if (res.ok) {
        setSaveSuccess(true);
        setTimeout(() => setSaveSuccess(false), 2500);
      } else {
        alert("Failed to save configuration. Please try again.");
      }
    } catch (err) {
      console.error("Save config error:", err);
      alert("Error saving configuration: " + err.message);
    } finally {
      setSaving(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div className="modal-overlay" onClick={onClose} style={{ zIndex: 9999 }}>
      <div 
        className="modal-content" 
        onClick={(e) => e.stopPropagation()} 
        style={{ maxWidth: '640px', width: '92%', maxHeight: '88vh', display: 'flex', flexDirection: 'column' }}
      >
        {/* Header */}
        <div className="modal-header" style={{ padding: '16px 20px', borderBottom: '1px solid var(--border-color)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Sliders size={20} color="var(--accent-wa)" />
            <h3 style={{ margin: 0, fontSize: '17px', color: '#e9edef' }}>WhatsApp Flow & Order Settings</h3>
          </div>
          <button className="header-btn" onClick={onClose} style={{ background: 'transparent', border: 'none', color: '#8696a0', cursor: 'pointer' }}>
            <X size={20} />
          </button>
        </div>

        {/* Scrollable Content */}
        <div style={{ padding: '20px', overflowY: 'auto', flex: 1, color: '#d1d7db', fontSize: '14px' }}>
          {loading ? (
            <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '200px' }}>
              <Loader2 size={32} className="animate-spin" color="var(--accent-wa)" />
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '22px' }}>
              
              {/* 1. Target Broker Selection */}
              <div style={{ background: '#111b21', padding: '16px', borderRadius: '8px', border: '1px solid #222e35' }}>
                <label style={{ fontWeight: 600, color: '#e9edef', display: 'block', marginBottom: '8px' }}>
                  1. Active Target Broker (Order Destination)
                </label>
                <div style={{ display: 'flex', gap: '16px', marginBottom: '12px' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer' }}>
                    <input 
                      type="radio" 
                      name="broker_mode" 
                      value="selected_broker" 
                      checked={brokerRoutingMode === 'selected_broker'}
                      onChange={() => setBrokerRoutingMode('selected_broker')}
                    />
                    <span>Single Target Broker</span>
                  </label>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer' }}>
                    <input 
                      type="radio" 
                      name="broker_mode" 
                      value="client_broker" 
                      checked={brokerRoutingMode === 'client_broker'}
                      onChange={() => setBrokerRoutingMode('client_broker')}
                    />
                    <span>Client-Attached Broker</span>
                  </label>
                </div>

                {brokerRoutingMode === 'selected_broker' && (
                  <div>
                    <select 
                      value={selectedBrokerId} 
                      onChange={(e) => handleBrokerChange(e.target.value)}
                      style={{
                        width: '100%',
                        padding: '10px 12px',
                        borderRadius: '6px',
                        border: '1px solid #2a3942',
                        background: '#202c33',
                        color: '#e9edef',
                        fontSize: '14px',
                        outline: 'none'
                      }}
                    >
                      {brokers.map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.username} {b.first_name ? `(${b.first_name} ${b.last_name || ''})` : ''} {b.phone_number ? `• ${b.phone_number}` : ''} [ID: {b.id}]
                        </option>
                      ))}
                    </select>
                    <p style={{ margin: '6px 0 0', fontSize: '12px', color: '#8696a0' }}>
                      All incoming orders from WhatsApp Flow will be placed under this selected broker.
                    </p>
                  </div>
                )}
              </div>

              {/* 2. Allowed Order Side */}
              <div style={{ background: '#111b21', padding: '16px', borderRadius: '8px', border: '1px solid #222e35' }}>
                <label style={{ fontWeight: 600, color: '#e9edef', display: 'block', marginBottom: '8px' }}>
                  2. Allowed Order Action
                </label>
                <div style={{ display: 'flex', gap: '20px' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer' }}>
                    <input 
                      type="radio" 
                      name="sides" 
                      value="BUY" 
                      checked={allowedSides === 'BUY'}
                      onChange={() => setAllowedSides('BUY')}
                    />
                    <span>BUY Only (No Sell option)</span>
                  </label>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer' }}>
                    <input 
                      type="radio" 
                      name="sides" 
                      value="SELL" 
                      checked={allowedSides === 'SELL'}
                      onChange={() => setAllowedSides('SELL')}
                    />
                    <span>SELL Only</span>
                  </label>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer' }}>
                    <input 
                      type="radio" 
                      name="sides" 
                      value="BOTH" 
                      checked={allowedSides === 'BOTH'}
                      onChange={() => setAllowedSides('BOTH')}
                    />
                    <span>Both BUY & SELL</span>
                  </label>
                </div>
              </div>

              {/* 3. Selective IPOs */}
              <div style={{ background: '#111b21', padding: '16px', borderRadius: '8px', border: '1px solid #222e35' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '10px' }}>
                  <label style={{ fontWeight: 600, color: '#e9edef' }}>
                    3. IPOs Visible in WhatsApp Flow ({selectedIpoIds.length > 0 ? `${selectedIpoIds.length} Selected` : 'All Active Shown'})
                  </label>
                  <div style={{ display: 'flex', gap: '10px', fontSize: '12px' }}>
                    <button type="button" onClick={selectAllIpos} style={{ background: 'none', border: 'none', color: 'var(--accent-wa)', cursor: 'pointer' }}>Select All</button>
                    <span style={{ color: '#8696a0' }}>|</span>
                    <button type="button" onClick={clearIpoSelection} style={{ background: 'none', border: 'none', color: '#8696a0', cursor: 'pointer' }}>Show All</button>
                  </div>
                </div>

                <div style={{ maxHeight: '140px', overflowY: 'auto', border: '1px solid #2a3942', borderRadius: '6px', padding: '8px 12px', background: '#0b141a' }}>
                  {availableIpos.length === 0 ? (
                    <div style={{ color: '#8696a0', fontSize: '13px', padding: '10px 0', textAlign: 'center' }}>
                      No active IPOs found for this broker.
                    </div>
                  ) : (
                    availableIpos.map((ipo) => (
                      <label key={ipo.id} style={{ display: 'flex', alignItems: 'center', gap: '8px', padding: '6px 0', cursor: 'pointer', borderBottom: '1px solid #182229' }}>
                        <input 
                          type="checkbox" 
                          checked={selectedIpoIds.includes(ipo.id)}
                          onChange={() => toggleIpo(ipo.id)}
                        />
                        <span style={{ color: '#e9edef' }}>{ipo.name}</span>
                      </label>
                    ))
                  )}
                </div>
              </div>

              {/* 4. Pricing & Rate Locking Mode */}
              <div style={{ background: '#111b21', padding: '16px', borderRadius: '8px', border: '1px solid #222e35' }}>
                <label style={{ fontWeight: 600, color: '#e9edef', display: 'block', marginBottom: '8px' }}>
                  4. Pricing & Rate Mode
                </label>
                <div style={{ display: 'flex', gap: '20px', marginBottom: '14px' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer' }}>
                    <input 
                      type="radio" 
                      name="pricing_mode" 
                      value="OPEN" 
                      checked={pricingMode === 'OPEN'}
                      onChange={() => setPricingMode('OPEN')}
                    />
                    <span>Open Bidding (Client types their rate)</span>
                  </label>
                  <label style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer' }}>
                    <input 
                      type="radio" 
                      name="pricing_mode" 
                      value="FIXED" 
                      checked={pricingMode === 'FIXED'}
                      onChange={() => setPricingMode('FIXED')}
                    />
                    <span>Fixed Price (Rate is locked & read-only)</span>
                  </label>
                </div>

                {pricingMode === 'FIXED' && (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px', marginTop: '10px' }}>
                    <div>
                      <label style={{ fontSize: '12px', color: '#8696a0', display: 'block', marginBottom: '4px' }}>Retail Kostak Rate (₹)</label>
                      <input 
                        type="number" 
                        placeholder="e.g. 450"
                        value={fixedRates.retail_kostak}
                        onChange={(e) => setFixedRates({ ...fixedRates, retail_kostak: e.target.value })}
                        style={{ width: '100%', padding: '8px 10px', background: '#202c33', border: '1px solid #2a3942', borderRadius: '4px', color: 'white' }}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '12px', color: '#8696a0', display: 'block', marginBottom: '4px' }}>Retail Subject To Rate (₹)</label>
                      <input 
                        type="number" 
                        placeholder="e.g. 8000"
                        value={fixedRates.retail_subject_to}
                        onChange={(e) => setFixedRates({ ...fixedRates, retail_subject_to: e.target.value })}
                        style={{ width: '100%', padding: '8px 10px', background: '#202c33', border: '1px solid #2a3942', borderRadius: '4px', color: 'white' }}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '12px', color: '#8696a0', display: 'block', marginBottom: '4px' }}>SHNI Kostak Rate (₹)</label>
                      <input 
                        type="number" 
                        placeholder="e.g. 1000"
                        value={fixedRates.shni_kostak}
                        onChange={(e) => setFixedRates({ ...fixedRates, shni_kostak: e.target.value })}
                        style={{ width: '100%', padding: '8px 10px', background: '#202c33', border: '1px solid #2a3942', borderRadius: '4px', color: 'white' }}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '12px', color: '#8696a0', display: 'block', marginBottom: '4px' }}>SHNI Subject To Rate (₹)</label>
                      <input 
                        type="number" 
                        placeholder="e.g. 15000"
                        value={fixedRates.shni_subject_to}
                        onChange={(e) => setFixedRates({ ...fixedRates, shni_subject_to: e.target.value })}
                        style={{ width: '100%', padding: '8px 10px', background: '#202c33', border: '1px solid #2a3942', borderRadius: '4px', color: 'white' }}
                      />
                    </div>
                  </div>
                )}
              </div>

            </div>
          )}
        </div>

        {/* Footer */}
        <div style={{ padding: '16px 20px', borderTop: '1px solid var(--border-color)', display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: '12px', background: '#111b21' }}>
          <button 
            type="button" 
            onClick={onClose}
            style={{ padding: '8px 16px', background: 'transparent', border: '1px solid #3b4a54', color: '#d1d7db', borderRadius: '6px', cursor: 'pointer', fontSize: '14px' }}
          >
            Cancel
          </button>
          <button 
            type="button" 
            onClick={handleSave}
            disabled={saving}
            style={{ 
              padding: '8px 20px', 
              background: saveSuccess ? '#00a884' : 'var(--accent-wa)', 
              border: 'none', 
              color: 'white', 
              borderRadius: '6px', 
              cursor: saving ? 'not-allowed' : 'pointer', 
              fontWeight: 600, 
              fontSize: '14px',
              display: 'flex',
              alignItems: 'center',
              gap: '6px'
            }}
          >
            {saving ? (
              <>
                <Loader2 size={16} className="animate-spin" />
                <span>Saving...</span>
              </>
            ) : saveSuccess ? (
              <>
                <Check size={16} />
                <span>Saved & Live!</span>
              </>
            ) : (
              <>
                <Save size={16} />
                <span>Save Live Flow Config</span>
              </>
            )}
          </button>
        </div>

      </div>
    </div>
  );
};
