import React, { useState, useEffect } from 'react';
import { 
  Sliders, Check, Loader2, Save, ArrowLeft, Building2, 
  ShoppingCart, Layers, DollarSign, ShieldCheck, RefreshCw,
  Search, Info, ExternalLink
} from 'lucide-react';

export const AdminPage = ({ onBack, username }) => {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const [activeTab, setActiveTab] = useState('flow'); // 'flow', 'templates', 'logs'
  const [ipoSearch, setIpoSearch] = useState('');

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
  const loadConfig = async () => {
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
  };

  useEffect(() => {
    loadConfig();
  }, []);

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

  const loadAllSystemIpos = async () => {
    try {
      const res = await fetch('/chat-api/ipos?scope=all');
      if (res.ok) {
        const ipoList = await res.json();
        setAvailableIpos(ipoList);
      }
    } catch (err) {
      console.warn("Failed to load all system IPOs:", err);
    }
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
        updated_by: username || 'admin'
      };

      const res = await fetch('/chat-api/flow-config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      if (res.ok) {
        setSaveSuccess(true);
        setTimeout(() => setSaveSuccess(false), 3000);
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

  const currentBroker = brokers.find(b => b.id === selectedBrokerId);
  const filteredIpos = availableIpos.filter(ipo => 
    ipo.name.toLowerCase().includes(ipoSearch.toLowerCase())
  );

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100vh', width: '100vw', backgroundColor: '#0b141a', color: '#e9edef', fontFamily: 'inherit', overflow: 'hidden' }}>
      
      {/* 1. Top Navigation Bar */}
      <header style={{
        height: '56px',
        backgroundColor: '#111b21',
        borderBottom: '1px solid #222e35',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '0 24px',
        flexShrink: 0
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
          <button
            type="button"
            onClick={onBack}
            style={{
              background: '#202c33',
              border: '1px solid #2a3942',
              color: '#00a884',
              borderRadius: '6px',
              padding: '6px 14px',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              fontSize: '13px',
              fontWeight: 600,
              transition: 'background 0.2s'
            }}
          >
            <ArrowLeft size={16} />
            <span>Back to Live Chat</span>
          </button>

          <div style={{ height: '24px', width: '1px', backgroundColor: '#2a3942' }}></div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <div style={{ background: '#00a88422', padding: '6px', borderRadius: '6px' }}>
              <Sliders size={20} color="#00a884" />
            </div>
            <div>
              <h2 style={{ margin: 0, fontSize: '16px', fontWeight: 600, color: '#e9edef' }}>
                WhatsApp Flow & Automation Admin
              </h2>
              <span style={{ fontSize: '12px', color: '#8696a0' }}>
                Configure live flow rules, target broker, bidding controls, and pricing locks
              </span>
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
          <button
            type="button"
            onClick={loadConfig}
            title="Refresh settings"
            style={{
              background: 'transparent',
              border: '1px solid #2a3942',
              color: '#8696a0',
              borderRadius: '6px',
              padding: '6px 10px',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              fontSize: '12px'
            }}
          >
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            <span>Refresh</span>
          </button>

          <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            style={{
              background: saveSuccess ? '#00a884' : '#00a884',
              border: 'none',
              color: 'white',
              borderRadius: '6px',
              padding: '8px 22px',
              cursor: saving ? 'not-allowed' : 'pointer',
              fontWeight: 600,
              fontSize: '14px',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              boxShadow: '0 2px 6px rgba(0, 168, 132, 0.3)'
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
                <span>Saved & Active!</span>
              </>
            ) : (
              <>
                <Save size={16} />
                <span>Save Configuration</span>
              </>
            )}
          </button>
        </div>
      </header>

      {/* 2. Main Body with Side Tabs & Content */}
      <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
        
        {/* Left Sub-Nav Tabs */}
        <nav style={{
          width: '240px',
          backgroundColor: '#111b21',
          borderRight: '1px solid #222e35',
          padding: '20px 12px',
          display: 'flex',
          flexDirection: 'column',
          gap: '6px',
          flexShrink: 0
        }}>
          <button
            type="button"
            onClick={() => setActiveTab('flow')}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '12px',
              padding: '10px 14px',
              borderRadius: '8px',
              border: 'none',
              background: activeTab === 'flow' ? '#202c33' : 'transparent',
              color: activeTab === 'flow' ? '#00a884' : '#8696a0',
              fontWeight: activeTab === 'flow' ? 600 : 500,
              fontSize: '14px',
              cursor: 'pointer',
              textAlign: 'left'
            }}
          >
            <Sliders size={18} />
            <span>Flow & Bidding Rules</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('templates')}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '12px',
              padding: '10px 14px',
              borderRadius: '8px',
              border: 'none',
              background: activeTab === 'templates' ? '#202c33' : 'transparent',
              color: activeTab === 'templates' ? '#00a884' : '#8696a0',
              fontWeight: activeTab === 'templates' ? 600 : 500,
              fontSize: '14px',
              cursor: 'pointer',
              textAlign: 'left'
            }}
          >
            <Layers size={18} />
            <span>Templates & Broadcast</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('logs')}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '12px',
              padding: '10px 14px',
              borderRadius: '8px',
              border: 'none',
              background: activeTab === 'logs' ? '#202c33' : 'transparent',
              color: activeTab === 'logs' ? '#00a884' : '#8696a0',
              fontWeight: activeTab === 'logs' ? 600 : 500,
              fontSize: '14px',
              cursor: 'pointer',
              textAlign: 'left'
            }}
          >
            <ShieldCheck size={18} />
            <span>System Status & Logs</span>
          </button>

          <div style={{ marginTop: 'auto', padding: '14px', background: '#202c33', borderRadius: '8px', fontSize: '12px', color: '#8696a0' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#00a884', fontWeight: 600, marginBottom: '4px' }}>
              <Info size={14} />
              <span>Real-Time Sync</span>
            </div>
            Settings saved here take effect immediately on Meta's WhatsApp servers for all customers.
          </div>
        </nav>

        {/* Right Scrollable Content Area */}
        <main style={{ flex: 1, overflowY: 'auto', padding: '28px 36px' }}>
          {loading ? (
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: '60vh', gap: '16px' }}>
              <Loader2 size={40} className="animate-spin" color="#00a884" />
              <span style={{ color: '#8696a0', fontSize: '14px' }}>Loading configuration from server...</span>
            </div>
          ) : activeTab === 'flow' ? (
            <div style={{ maxWidth: '960px', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: '28px' }}>
              
              {/* Card 1: Active Target Broker */}
              <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '24px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '8px' }}>
                  <Building2 size={20} color="#00a884" />
                  <h3 style={{ margin: 0, fontSize: '17px', fontWeight: 600, color: '#e9edef' }}>
                    1. Target Broker for WhatsApp Orders
                  </h3>
                </div>
                <p style={{ margin: '0 0 18px', fontSize: '13px', color: '#8696a0' }}>
                  Choose which broker's account receives all orders placed through the WhatsApp Flow.
                </p>

                <div style={{ display: 'flex', gap: '18px', marginBottom: '16px' }}>
                  <label style={{
                    flex: 1,
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    padding: '14px 18px',
                    borderRadius: '8px',
                    border: `1px solid ${brokerRoutingMode === 'selected_broker' ? '#00a884' : '#2a3942'}`,
                    backgroundColor: brokerRoutingMode === 'selected_broker' ? '#00a88415' : '#202c33',
                    cursor: 'pointer'
                  }}>
                    <input
                      type="radio"
                      name="broker_routing_mode"
                      value="selected_broker"
                      checked={brokerRoutingMode === 'selected_broker'}
                      onChange={() => setBrokerRoutingMode('selected_broker')}
                    />
                    <div>
                      <div style={{ fontWeight: 600, color: '#e9edef', fontSize: '14px' }}>Single Target Broker (Recommended)</div>
                      <div style={{ fontSize: '12px', color: '#8696a0' }}>All WhatsApp orders route to one chosen broker account</div>
                    </div>
                  </label>

                  <label style={{
                    flex: 1,
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    padding: '14px 18px',
                    borderRadius: '8px',
                    border: `1px solid ${brokerRoutingMode === 'client_broker' ? '#00a884' : '#2a3942'}`,
                    backgroundColor: brokerRoutingMode === 'client_broker' ? '#00a88415' : '#202c33',
                    cursor: 'pointer'
                  }}>
                    <input
                      type="radio"
                      name="broker_routing_mode"
                      value="client_broker"
                      checked={brokerRoutingMode === 'client_broker'}
                      onChange={() => setBrokerRoutingMode('client_broker')}
                    />
                    <div>
                      <div style={{ fontWeight: 600, color: '#e9edef', fontSize: '14px' }}>Client-Attached Broker</div>
                      <div style={{ fontSize: '12px', color: '#8696a0' }}>Routes orders to the broker each customer is assigned to in GroupDetail</div>
                    </div>
                  </label>
                </div>

                {brokerRoutingMode === 'selected_broker' && (
                  <div style={{ marginTop: '12px' }}>
                    <label style={{ display: 'block', fontSize: '13px', fontWeight: 500, color: '#8696a0', marginBottom: '6px' }}>
                      Select Active Broker:
                    </label>
                    <select
                      value={selectedBrokerId}
                      onChange={(e) => handleBrokerChange(e.target.value)}
                      style={{
                        width: '100%',
                        padding: '12px 16px',
                        borderRadius: '8px',
                        border: '1px solid #2a3942',
                        backgroundColor: '#202c33',
                        color: '#e9edef',
                        fontSize: '15px',
                        outline: 'none',
                        cursor: 'pointer'
                      }}
                    >
                      {brokers.map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.username} {b.first_name ? `(${b.first_name} ${b.last_name || ''})` : ''} {b.phone_number ? `• ${b.phone_number}` : ''} [Broker ID: {b.id}]
                        </option>
                      ))}
                    </select>

                    {currentBroker && (
                      <div style={{ marginTop: '10px', fontSize: '12px', color: '#00a884', display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <Check size={14} />
                        <span>Active Target: <b>{currentBroker.username}</b> (ID #{currentBroker.id})</span>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Card 2: Allowed Order Action */}
              <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '24px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '8px' }}>
                  <ShoppingCart size={20} color="#00a884" />
                  <h3 style={{ margin: 0, fontSize: '17px', fontWeight: 600, color: '#e9edef' }}>
                    2. Allowed Order Action
                  </h3>
                </div>
                <p style={{ margin: '0 0 18px', fontSize: '13px', color: '#8696a0' }}>
                  Control whether clients can submit BUY, SELL, or both. Non-allowed options are hidden on WhatsApp.
                </p>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '16px' }}>
                  <div
                    onClick={() => setAllowedSides('BUY')}
                    style={{
                      padding: '16px',
                      borderRadius: '8px',
                      border: `1px solid ${allowedSides === 'BUY' ? '#00a884' : '#2a3942'}`,
                      backgroundColor: allowedSides === 'BUY' ? '#00a88415' : '#202c33',
                      cursor: 'pointer',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '4px'
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontWeight: 600, color: '#00a884', fontSize: '15px' }}>🟢 BUY Only</span>
                      <input type="radio" checked={allowedSides === 'BUY'} readOnly />
                    </div>
                    <span style={{ fontSize: '12px', color: '#8696a0' }}>Clients can only buy; Sell option is removed</span>
                  </div>

                  <div
                    onClick={() => setAllowedSides('SELL')}
                    style={{
                      padding: '16px',
                      borderRadius: '8px',
                      border: `1px solid ${allowedSides === 'SELL' ? '#ff5252' : '#2a3942'}`,
                      backgroundColor: allowedSides === 'SELL' ? '#ff525215' : '#202c33',
                      cursor: 'pointer',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '4px'
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontWeight: 600, color: '#ff5252', fontSize: '15px' }}>🔴 SELL Only</span>
                      <input type="radio" checked={allowedSides === 'SELL'} readOnly />
                    </div>
                    <span style={{ fontSize: '12px', color: '#8696a0' }}>Clients can only sell</span>
                  </div>

                  <div
                    onClick={() => setAllowedSides('BOTH')}
                    style={{
                      padding: '16px',
                      borderRadius: '8px',
                      border: `1px solid ${allowedSides === 'BOTH' ? '#53bdeb' : '#2a3942'}`,
                      backgroundColor: allowedSides === 'BOTH' ? '#53bdeb15' : '#202c33',
                      cursor: 'pointer',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '4px'
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontWeight: 600, color: '#53bdeb', fontSize: '15px' }}>🔵 Both BUY & SELL</span>
                      <input type="radio" checked={allowedSides === 'BOTH'} readOnly />
                    </div>
                    <span style={{ fontSize: '12px', color: '#8696a0' }}>Client can choose Buy or Sell on screen</span>
                  </div>
                </div>
              </div>

              {/* Card 3: Selective IPO Display */}
              <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '24px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                    <Layers size={20} color="#00a884" />
                    <h3 style={{ margin: 0, fontSize: '17px', fontWeight: 600, color: '#e9edef' }}>
                      3. Visible IPOs in WhatsApp Flow
                    </h3>
                  </div>
                  <div style={{ display: 'flex', gap: '12px', fontSize: '13px' }}>
                    <button type="button" onClick={loadAllSystemIpos} style={{ background: 'none', border: 'none', color: '#53bdeb', cursor: 'pointer', fontWeight: 500 }}>
                      🌐 Show All System IPOs
                    </button>
                    <span style={{ color: '#2a3942' }}>|</span>
                    <button type="button" onClick={selectAllIpos} style={{ background: 'none', border: 'none', color: '#00a884', cursor: 'pointer', fontWeight: 500 }}>
                      Select All ({availableIpos.length})
                    </button>
                    <span style={{ color: '#2a3942' }}>|</span>
                    <button type="button" onClick={clearIpoSelection} style={{ background: 'none', border: 'none', color: '#8696a0', cursor: 'pointer', fontWeight: 500 }}>
                      Clear Selection (Show All)
                    </button>
                  </div>
                </div>
                <p style={{ margin: '0 0 16px', fontSize: '13px', color: '#8696a0' }}>
                  Pick exactly which active IPOs to include in the WhatsApp dropdown. Unchecked IPOs will be hidden from clients.
                </p>

                {/* IPO Search Box */}
                <div style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '10px',
                  backgroundColor: '#202c33',
                  padding: '8px 14px',
                  borderRadius: '8px',
                  marginBottom: '14px',
                  border: '1px solid #2a3942'
                }}>
                  <Search size={16} color="#8696a0" />
                  <input
                    type="text"
                    placeholder="Search IPO name..."
                    value={ipoSearch}
                    onChange={(e) => setIpoSearch(e.target.value)}
                    style={{ background: 'transparent', border: 'none', color: '#e9edef', width: '100%', outline: 'none', fontSize: '14px' }}
                  />
                </div>

                {/* IPO Checklist Grid */}
                <div style={{
                  maxHeight: '260px',
                  overflowY: 'auto',
                  border: '1px solid #2a3942',
                  borderRadius: '8px',
                  backgroundColor: '#0b141a',
                  padding: '8px 12px'
                }}>
                  {filteredIpos.length === 0 ? (
                    <div style={{ padding: '24px', textAlign: 'center', color: '#8696a0', fontSize: '14px' }}>
                      No active IPOs match your search or broker.
                    </div>
                  ) : (
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' }}>
                      {filteredIpos.map((ipo) => {
                        const isSelected = selectedIpoIds.includes(ipo.id);
                        return (
                          <div
                            key={ipo.id}
                            onClick={() => toggleIpo(ipo.id)}
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              gap: '10px',
                              padding: '10px 12px',
                              borderRadius: '6px',
                              backgroundColor: isSelected ? '#00a88415' : '#111b21',
                              border: `1px solid ${isSelected ? '#00a884' : '#222e35'}`,
                              cursor: 'pointer'
                            }}
                          >
                            <input
                              type="checkbox"
                              checked={isSelected}
                              onChange={() => {}} // handled by div click
                            />
                            <span style={{ fontSize: '13.5px', color: isSelected ? '#e9edef' : '#aebac1', fontWeight: isSelected ? 600 : 400 }}>
                              {ipo.name}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                <div style={{ marginTop: '10px', fontSize: '12px', color: '#8696a0' }}>
                  {selectedIpoIds.length === 0 
                    ? "✨ Currently showing all active IPOs of the selected broker."
                    : `✨ Filter active: only the ${selectedIpoIds.length} selected IPO(s) will be visible in the flow.`}
                </div>
              </div>

              {/* Card 4: Pricing Mode & Rate Lock */}
              <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '24px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '8px' }}>
                  <DollarSign size={20} color="#00a884" />
                  <h3 style={{ margin: 0, fontSize: '17px', fontWeight: 600, color: '#e9edef' }}>
                    4. Pricing & Rate Locking Controls
                  </h3>
                </div>
                <p style={{ margin: '0 0 18px', fontSize: '13px', color: '#8696a0' }}>
                  Lock the bidding rate so clients cannot edit the price, or allow open client bidding.
                </p>

                <div style={{ display: 'flex', gap: '18px', marginBottom: '20px' }}>
                  <label style={{
                    flex: 1,
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    padding: '14px 18px',
                    borderRadius: '8px',
                    border: `1px solid ${pricingMode === 'OPEN' ? '#00a884' : '#2a3942'}`,
                    backgroundColor: pricingMode === 'OPEN' ? '#00a88415' : '#202c33',
                    cursor: 'pointer'
                  }}>
                    <input
                      type="radio"
                      name="pricing_mode"
                      value="OPEN"
                      checked={pricingMode === 'OPEN'}
                      onChange={() => setPricingMode('OPEN')}
                    />
                    <div>
                      <div style={{ fontWeight: 600, color: '#e9edef', fontSize: '14px' }}>Open Bidding (Client Enters Rate)</div>
                      <div style={{ fontSize: '12px', color: '#8696a0' }}>Clients type their own Kostak or Subject To rate</div>
                    </div>
                  </label>

                  <label style={{
                    flex: 1,
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    padding: '14px 18px',
                    borderRadius: '8px',
                    border: `1px solid ${pricingMode === 'FIXED' ? '#00a884' : '#2a3942'}`,
                    backgroundColor: pricingMode === 'FIXED' ? '#00a88415' : '#202c33',
                    cursor: 'pointer'
                  }}>
                    <input
                      type="radio"
                      name="pricing_mode"
                      value="FIXED"
                      checked={pricingMode === 'FIXED'}
                      onChange={() => setPricingMode('FIXED')}
                    />
                    <div>
                      <div style={{ fontWeight: 600, color: '#e9edef', fontSize: '14px' }}>Fixed Price (Rate is Locked & Read-Only)</div>
                      <div style={{ fontSize: '12px', color: '#8696a0' }}>You set the rate; clients can only choose Quantity</div>
                    </div>
                  </label>
                </div>

                {pricingMode === 'FIXED' && (
                  <div style={{
                    backgroundColor: '#0b141a',
                    padding: '18px',
                    borderRadius: '8px',
                    border: '1px solid #2a3942'
                  }}>
                    <div style={{ fontSize: '13px', fontWeight: 600, color: '#00a884', marginBottom: '14px' }}>
                      Set Fixed Default Rates (₹):
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '16px' }}>
                      <div>
                        <label style={{ fontSize: '12px', color: '#8696a0', display: 'block', marginBottom: '6px' }}>Retail Kostak Rate (₹)</label>
                        <input
                          type="number"
                          placeholder="e.g. 450"
                          value={fixedRates.retail_kostak}
                          onChange={(e) => setFixedRates({ ...fixedRates, retail_kostak: e.target.value })}
                          style={{ width: '100%', padding: '10px 12px', backgroundColor: '#202c33', border: '1px solid #2a3942', borderRadius: '6px', color: '#e9edef', fontSize: '14px' }}
                        />
                      </div>
                      <div>
                        <label style={{ fontSize: '12px', color: '#8696a0', display: 'block', marginBottom: '6px' }}>Retail Subject To (₹)</label>
                        <input
                          type="number"
                          placeholder="e.g. 8000"
                          value={fixedRates.retail_subject_to}
                          onChange={(e) => setFixedRates({ ...fixedRates, retail_subject_to: e.target.value })}
                          style={{ width: '100%', padding: '10px 12px', backgroundColor: '#202c33', border: '1px solid #2a3942', borderRadius: '6px', color: '#e9edef', fontSize: '14px' }}
                        />
                      </div>
                      <div>
                        <label style={{ fontSize: '12px', color: '#8696a0', display: 'block', marginBottom: '6px' }}>SHNI Kostak Rate (₹)</label>
                        <input
                          type="number"
                          placeholder="e.g. 1000"
                          value={fixedRates.shni_kostak}
                          onChange={(e) => setFixedRates({ ...fixedRates, shni_kostak: e.target.value })}
                          style={{ width: '100%', padding: '10px 12px', backgroundColor: '#202c33', border: '1px solid #2a3942', borderRadius: '6px', color: '#e9edef', fontSize: '14px' }}
                        />
                      </div>
                      <div>
                        <label style={{ fontSize: '12px', color: '#8696a0', display: 'block', marginBottom: '6px' }}>SHNI Subject To (₹)</label>
                        <input
                          type="number"
                          placeholder="e.g. 15000"
                          value={fixedRates.shni_subject_to}
                          onChange={(e) => setFixedRates({ ...fixedRates, shni_subject_to: e.target.value })}
                          style={{ width: '100%', padding: '10px 12px', backgroundColor: '#202c33', border: '1px solid #2a3942', borderRadius: '6px', color: '#e9edef', fontSize: '14px' }}
                        />
                      </div>
                      <div>
                        <label style={{ fontSize: '12px', color: '#8696a0', display: 'block', marginBottom: '6px' }}>BHNI Kostak Rate (₹)</label>
                        <input
                          type="number"
                          placeholder="e.g. 2000"
                          value={fixedRates.bhni_kostak}
                          onChange={(e) => setFixedRates({ ...fixedRates, bhni_kostak: e.target.value })}
                          style={{ width: '100%', padding: '10px 12px', backgroundColor: '#202c33', border: '1px solid #2a3942', borderRadius: '6px', color: '#e9edef', fontSize: '14px' }}
                        />
                      </div>
                      <div>
                        <label style={{ fontSize: '12px', color: '#8696a0', display: 'block', marginBottom: '6px' }}>BHNI Subject To (₹)</label>
                        <input
                          type="number"
                          placeholder="e.g. 30000"
                          value={fixedRates.bhni_subject_to}
                          onChange={(e) => setFixedRates({ ...fixedRates, bhni_subject_to: e.target.value })}
                          style={{ width: '100%', padding: '10px 12px', backgroundColor: '#202c33', border: '1px solid #2a3942', borderRadius: '6px', color: '#e9edef', fontSize: '14px' }}
                        />
                      </div>
                    </div>
                    <div style={{ marginTop: '12px', fontSize: '12.5px', color: '#53bdeb', display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <span>💡 <b>Smart Campaign Visibility:</b> Only categories with rates entered above will be shown to clients in WhatsApp. Leaving a rate empty automatically hides that category.</span>
                    </div>
                  </div>
                )}
              </div>

              {/* Bottom Save Bar */}
              <div style={{
                position: 'sticky',
                bottom: '16px',
                backgroundColor: '#111b21',
                padding: '16px 24px',
                borderRadius: '12px',
                border: '1px solid #222e35',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                boxShadow: '0 8px 24px rgba(0,0,0,0.5)'
              }}>
                <div style={{ fontSize: '13px', color: '#8696a0' }}>
                  Click <b>Save Configuration</b> to immediately update the live WhatsApp flow rules.
                </div>
                <button
                  type="button"
                  onClick={handleSave}
                  disabled={saving}
                  style={{
                    background: saveSuccess ? '#00a884' : '#00a884',
                    border: 'none',
                    color: 'white',
                    borderRadius: '8px',
                    padding: '10px 28px',
                    cursor: saving ? 'not-allowed' : 'pointer',
                    fontWeight: 600,
                    fontSize: '15px',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '8px'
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
                      <span>Saved & Active!</span>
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
          ) : activeTab === 'templates' ? (
            <div style={{ maxWidth: '960px', margin: '0 auto', backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '32px', textAlign: 'center' }}>
              <Layers size={48} color="#00a884" style={{ marginBottom: '16px' }} />
              <h3 style={{ margin: '0 0 8px', fontSize: '18px', color: '#e9edef' }}>WhatsApp Message Templates & Broadcast Campaigns</h3>
              <p style={{ color: '#8696a0', maxWidth: '520px', margin: '0 auto 20px', fontSize: '14px' }}>
                Create automated WhatsApp Flow broadcast triggers, customize confirmation messages, and launch bulk customer order campaigns.
              </p>
              <span style={{ display: 'inline-block', padding: '4px 12px', backgroundColor: '#202c33', borderRadius: '12px', fontSize: '12px', color: '#00a884' }}>
                Feature Ready for Phase 2 Expansion
              </span>
            </div>
          ) : (
            <div style={{ maxWidth: '960px', margin: '0 auto', backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '32px', textAlign: 'center' }}>
              <ShieldCheck size={48} color="#00a884" style={{ marginBottom: '16px' }} />
              <h3 style={{ margin: '0 0 8px', fontSize: '18px', color: '#e9edef' }}>Meta Webhook & Order Audit Logs</h3>
              <p style={{ color: '#8696a0', maxWidth: '520px', margin: '0 auto 20px', fontSize: '14px' }}>
                Inspect live incoming Meta payloads, encrypted Flow action traces, and order execution delivery status.
              </p>
              <span style={{ display: 'inline-block', padding: '4px 12px', backgroundColor: '#202c33', borderRadius: '12px', fontSize: '12px', color: '#00a884' }}>
                Feature Ready for Phase 2 Expansion
              </span>
            </div>
          )}
        </main>
      </div>

    </div>
  );
};
