import React, { useState, useEffect } from 'react';
import { 
  Sliders, Check, Loader2, Save, ArrowLeft, Building2, 
  ShoppingCart, Layers, DollarSign, ShieldCheck, RefreshCw,
  Search, Info, ExternalLink, Send, Users, Smartphone, AlertCircle,
  CheckSquare, Square, QrCode, CheckCircle2
} from 'lucide-react';
import { RateDashboardTab } from './RateDashboardTab';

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
  const [totalLots, setTotalLots] = useState('');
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

  // Campaign & Group Broadcast State
  const [groups, setGroups] = useState([]);
  const [selectedGroupIds, setSelectedGroupIds] = useState([]);
  const [groupSearch, setGroupSearch] = useState('');
  const [loadingGroups, setLoadingGroups] = useState(false);
  const [campaignTemplate, setCampaignTemplate] = useState('ipo_order_flow_v1');
  const [campaignFlowId, setCampaignFlowId] = useState('1032833092921731');
  const [availableFlows, setAvailableFlows] = useState([]);
  const [loadingFlows, setLoadingFlows] = useState(false);
  const [availableTemplates, setAvailableTemplates] = useState([]);
  const [loadingTemplates, setLoadingTemplates] = useState(false);
  const [connectedAccount, setConnectedAccount] = useState(null);
  const [campaignHeader, setCampaignHeader] = useState('');
  const [campaignBody, setCampaignBody] = useState('');
  const [campaignCta, setCampaignCta] = useState('Place IPO Order');
  const [broadcasting, setBroadcasting] = useState(false);
  const [broadcastResult, setBroadcastResult] = useState(null);

  // Excel / CSV Template Broadcast State
  const [excelFile, setExcelFile] = useState(null);
  const [excelTemplate, setExcelTemplate] = useState('ipo_schedule_update');
  const [excelVar1, setExcelVar1] = useState('Carlsberg India Limited');
  const [excelVar2, setExcelVar2] = useState('');
  const [excelBroadcasting, setExcelBroadcasting] = useState(false);

  // Phone Coexistence & Embedded Signup State
  const [connectingFB, setConnectingFB] = useState(false);
  const [fbSdkReady, setFbSdkReady] = useState(false);
  const [fbStatus, setFbStatus] = useState(null); // { type: 'success' | 'error' | 'info', message: string }

  // Load Meta Facebook JavaScript SDK
  useEffect(() => {
    if (window.FB) {
      setFbSdkReady(true);
      return;
    }

    window.fbAsyncInit = function() {
      try {
        window.FB.init({
          appId: '1808436580366942',
          cookie: true,
          xfbml: true,
          version: 'v24.0'
        });
        setFbSdkReady(true);
      } catch (e) {
        console.error('FB.init error:', e);
      }
    };

    const scriptId = 'facebook-jssdk';
    if (!document.getElementById(scriptId)) {
      const js = document.createElement('script');
      js.id = scriptId;
      js.src = 'https://connect.facebook.net/en_US/sdk.js';
      js.async = true;
      js.defer = true;
      js.crossOrigin = 'anonymous';
      js.onload = () => {
        if (window.FB) {
          try {
            window.FB.init({
              appId: '1808436580366942',
              cookie: true,
              xfbml: true,
              version: 'v24.0'
            });
            setFbSdkReady(true);
          } catch (e) {
            console.error('FB.init onload error:', e);
          }
        }
      };
      document.body.appendChild(js);
    }
  }, []);

  // Launch WhatsApp Coexistence Embedded Signup
  const handleLaunchCoexistence = () => {
    setConnectingFB(true);
    setFbStatus(null);

    if (!window.FB) {
      setConnectingFB(false);
      setFbStatus({
        type: 'error',
        message: 'Facebook SDK is initializing. Please wait 2 seconds and click again.'
      });
      return;
    }

    let signupSessionInfo = { waba_id: null, phone_number_id: null };

    const persistSignupResult = async (codeValue) => {
      if (!codeValue && !signupSessionInfo.waba_id && !signupSessionInfo.phone_number_id) return;
      try {
        const res = await fetch('/chat-api/embedded-signup/complete', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            broker_id: selectedBrokerId,
            code: codeValue || null,
            waba_id: signupSessionInfo.waba_id,
            phone_number_id: signupSessionInfo.phone_number_id,
            coexistence_enabled: true
          })
        });
        if (res.ok) {
          const saved = await res.json();
          setFbStatus({
            type: 'success',
            message: `🎉 Coexistence linked & saved! Phone ID: ${saved.phone_number_id} (WABA: ${saved.waba_id})`
          });
        }
      } catch (err) {
        console.warn('Embedded signup save error:', err);
      }
    };

    // Listen for postMessage from Meta's Embedded Signup popup
    const messageListener = (event) => {
      if (event.origin !== 'https://www.facebook.com' && event.origin !== 'https://web.facebook.com') return;
      try {
        const data = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
        if (data && (data.type === 'WA_EMBEDDED_SIGNUP' || data.event)) {
          console.log('[Meta Embedded Signup Event]', data);
          if (data.event === 'FINISH' || data.event === 'FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING') {
            signupSessionInfo = {
              waba_id: data.data?.waba_id || null,
              phone_number_id: data.data?.phone_number_id || null
            };
            persistSignupResult(null);
            setFbStatus({
              type: 'success',
              message: '🎉 Coexistence successfully established! Status will update to Connected in WhatsApp Manager.'
            });
            setConnectingFB(false);
          } else if (data.event === 'CANCEL') {
            setFbStatus({
              type: 'info',
              message: 'Meta signup flow was closed or cancelled.'
            });
            setConnectingFB(false);
          } else if (data.event === 'ERROR') {
            setFbStatus({
              type: 'error',
              message: `Signup error: ${data.data?.error_message || 'Error occurred in Meta dialog.'}`
            });
            setConnectingFB(false);
          }
        }
      } catch (err) {
        // Ignore non-json messages
      }
    };

    window.addEventListener('message', messageListener);

    try {
      window.FB.login(
        function (response) {
          setConnectingFB(false);
          console.log('[FB.login Response]', response);
          if (response && response.authResponse) {
            persistSignupResult(response.authResponse.code || null);
            setFbStatus({
              type: 'success',
              message: '✅ Linked successfully! WhatsApp Business App is now paired with your Cloud API.'
            });
          } else {
            setFbStatus({
              type: 'info',
              message: 'Meta login dialog finished.'
            });
          }
        },
        {
          config_id: '3467519410372588',
          response_type: 'code',
          override_default_response_type: true,
          extras: {
            setup: {},
            featureType: 'whatsapp_business_app_onboarding'
          }
        }
      );
    } catch (err) {
      setConnectingFB(false);
      setFbStatus({
        type: 'error',
        message: `Failed to open Meta popup: ${err.message}`
      });
    }
  };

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
        setTotalLots(data.total_lots ?? '');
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

  // Load groups for campaigns
  const loadGroups = async (brokerId) => {
    setLoadingGroups(true);
    try {
      const bId = brokerId || selectedBrokerId || 56;
      const res = await fetch(`/chat-api/groups?broker_id=${bId}`);
      if (res.ok) {
        const data = await res.json();
        setGroups(data);
      }
    } catch (err) {
      console.warn("Failed to load groups:", err);
    } finally {
      setLoadingGroups(false);
    }
  };

  const loadFlows = async (brokerId) => {
    setLoadingFlows(true);
    try {
      const bId = brokerId || selectedBrokerId || 56;
      const res = await fetch(`/chat-api/flows?broker_id=${bId}`);
      if (res.ok) {
        const data = await res.json();
        const list = data.flows || [];
        setAvailableFlows(list);
        if (list.length > 0 && !list.some(f => String(f.id) === String(campaignFlowId))) {
          setCampaignFlowId(String(list[0].id));
        }
      }
    } catch (err) {
      console.warn("Failed to load Meta flows:", err);
    } finally {
      setLoadingFlows(false);
    }
  };

  const loadConnectedAccount = async () => {
    try {
      const res = await fetch('/chat-api/whatsapp-accounts');
      if (res.ok) {
        const list = await res.json();
        setConnectedAccount(Array.isArray(list) && list.length > 0 ? list[0] : null);
      }
    } catch (err) {
      console.warn("Failed to load connected WhatsApp account:", err);
    }
  };

  const loadTemplates = async (brokerId) => {
    setLoadingTemplates(true);
    try {
      const bId = brokerId || selectedBrokerId || 56;
      const res = await fetch(`/chat-api/templates?broker_id=${bId}`);
      if (res.ok) {
        const data = await res.json();
        setAvailableTemplates(data.templates || []);
      }
    } catch (err) {
      console.warn("Failed to load Meta templates:", err);
    } finally {
      setLoadingTemplates(false);
    }
  };

  useEffect(() => {
    loadConnectedAccount();
  }, []);

  useEffect(() => {
    if (activeTab === 'templates') {
      if (groups.length === 0) loadGroups(selectedBrokerId);
      if (availableFlows.length === 0) loadFlows(selectedBrokerId);
      if (availableTemplates.length === 0) loadTemplates(selectedBrokerId);
    } else if (activeTab === 'coexistence') {
      loadConnectedAccount();
    }
  }, [activeTab, selectedBrokerId]);

  // Auto-populate default campaign header and body if blank
  useEffect(() => {
    if (!campaignHeader && availableIpos.length > 0) {
      const activeIpo = availableIpos.find(x => selectedIpoIds.includes(x.id)) || availableIpos[0];
      const ipoName = activeIpo ? activeIpo.name : 'DIKSHA POLYMERS';
      setCampaignHeader(`📈 ${ipoName} - BUY ORDER OPEN`);
    }
  }, [availableIpos, selectedIpoIds]);

  useEffect(() => {
    if (!campaignBody) {
      const rText = [];
      if (fixedRates.retail_kostak) rText.push(`Retail Kostak: ₹${fixedRates.retail_kostak}`);
      if (fixedRates.retail_subject_to) rText.push(`Subject To: ₹${fixedRates.retail_subject_to}`);
      if (fixedRates.shni_kostak) rText.push(`sHNI Kostak: ₹${fixedRates.shni_kostak}`);
      if (fixedRates.shni_subject_to) rText.push(`sHNI Subject To: ₹${fixedRates.shni_subject_to}`);
      const ratesSummary = rText.length > 0 ? rText.join(' | ') + '\n' : '';
      setCampaignBody(`${ratesSummary}Tap the button below to book your application quota live:`);
    }
  }, [fixedRates]);

  const toggleGroupSelection = (id) => {
    setSelectedGroupIds(prev =>
      prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]
    );
  };

  const selectAllGroups = () => {
    const filtered = filteredGroups.map(g => g.id);
    setSelectedGroupIds(filtered);
  };

  const deselectAllGroups = () => {
    setSelectedGroupIds([]);
  };

  const handleBroadcastCampaign = async () => {
    if (selectedGroupIds.length === 0) {
      alert("Please select at least one broker/group to broadcast.");
      return;
    }
    setBroadcasting(true);
    setBroadcastResult(null);
    try {
      const res = await fetch('/chat-api/campaigns/broadcast-flow', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          broker_id: selectedBrokerId,
          flow_id: campaignFlowId || '1032833092921731',
          template_name: campaignTemplate,
          header_text: campaignHeader,
          body_text: campaignBody,
          cta_text: campaignCta,
          group_ids: selectedGroupIds
        })
      });
      if (res.ok) {
        const result = await res.json();
        setBroadcastResult(result);
      } else {
        const err = await res.json();
        alert("Broadcast failed: " + (err.detail || res.statusText));
      }
    } catch (e) {
      alert("Error broadcasting campaign: " + e.message);
    } finally {
      setBroadcasting(false);
    }
  };

  const handleExcelBroadcast = async () => {
    if (!excelFile) {
      alert("Please select an .xlsx or .csv file first.");
      return;
    }
    if (!excelTemplate) {
      alert("Please select an approved template.");
      return;
    }
    const matched = availableTemplates.find(t => t.name === excelTemplate);
    const langCode = matched?.language || 'en';
    if (!window.confirm(`Send template "${excelTemplate}" to numbers in "${excelFile.name}" (max 250)?`)) {
      return;
    }
    setExcelBroadcasting(true);
    setBroadcastResult(null);
    try {
      const fd = new FormData();
      fd.append('file', excelFile);
      fd.append('template_name', excelTemplate);
      fd.append('language_code', langCode);
      fd.append('var1', excelVar1);
      fd.append('var2', excelVar2);
      fd.append('broker_id', String(selectedBrokerId || 56));
      fd.append('max_targets', '250');

      const res = await fetch('/chat-api/campaigns/broadcast-excel', {
        method: 'POST',
        body: fd,
      });
      if (res.ok) {
        const result = await res.json();
        setBroadcastResult(result);
      } else {
        const err = await res.json().catch(() => ({}));
        alert("Excel broadcast failed: " + (err.detail || res.statusText));
      }
    } catch (e) {
      alert("Error broadcasting Excel list: " + e.message);
    } finally {
      setExcelBroadcasting(false);
    }
  };

  const filteredGroups = groups.filter(g =>
    (g.name && g.name.toLowerCase().includes(groupSearch.toLowerCase())) ||
    (g.mobile && g.mobile.includes(groupSearch))
  );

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
        total_lots: totalLots !== '' ? parseInt(totalLots, 10) : null,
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
            onClick={() => setActiveTab('coexistence')}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '12px',
              padding: '10px 14px',
              borderRadius: '8px',
              border: 'none',
              background: activeTab === 'coexistence' ? '#202c33' : 'transparent',
              color: activeTab === 'coexistence' ? '#00a884' : '#8696a0',
              fontWeight: activeTab === 'coexistence' ? 600 : 500,
              fontSize: '14px',
              cursor: 'pointer',
              textAlign: 'left'
            }}
          >
            <QrCode size={18} />
            <span>Phone Coexistence & QR</span>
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

              {/* Card 3: Selective IPO Display (Commented out — IPOs with active Qty/Rates auto-appear)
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
                              onChange={() => {}}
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
              */}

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

                {pricingMode === 'FIXED' ? (
                  <div style={{ marginTop: '16px' }}>
                    <RateDashboardTab brokerId={selectedBrokerId} availableIpos={availableIpos} />
                  </div>
                ) : (
                  <div style={{
                    backgroundColor: '#0b141a',
                    padding: '18px',
                    borderRadius: '8px',
                    border: '1px solid #2a3942'
                  }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
                      <Layers size={16} color="#00a884" />
                      <span style={{ fontSize: '14px', fontWeight: 600, color: '#e9edef' }}>
                        Application Quota &amp; Limit (Optional)
                      </span>
                    </div>
                    <p style={{ fontSize: '12px', color: '#8696a0', margin: '0 0 12px' }}>
                      Cap total applications for Open Bidding today. Leave blank for unlimited.
                    </p>
                    <div style={{ maxWidth: '320px' }}>
                      <input
                        type="number"
                        placeholder="e.g. 100"
                        value={totalLots}
                        onChange={(e) => setTotalLots(e.target.value)}
                        style={{
                          width: '100%',
                          padding: '9px 12px',
                          backgroundColor: '#202c33',
                          border: '1px solid #2a3942',
                          borderRadius: '6px',
                          color: '#e9edef',
                          fontSize: '14px'
                        }}
                      />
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
            <div style={{ maxWidth: '1100px', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: '24px' }}>
              
              {/* Header Card */}
              <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '24px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <h3 style={{ margin: '0 0 4px', fontSize: '18px', color: '#e9edef', display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <Send size={20} color="#00a884" />
                    WhatsApp Flow Campaign Broadcast
                  </h3>
                  <p style={{ margin: 0, fontSize: '13px', color: '#8696a0' }}>
                    Dispatch native IPO Flow order cards to your broker client groups with a single click.
                  </p>
                </div>
                <button
                  onClick={() => loadGroups(selectedBrokerId)}
                  style={{
                    display: 'flex', alignItems: 'center', gap: '6px',
                    backgroundColor: '#202c33', color: '#e9edef', border: 'none',
                    padding: '8px 14px', borderRadius: '8px', cursor: 'pointer', fontSize: '13px'
                  }}
                >
                  <RefreshCw size={14} className={loadingGroups ? "animate-spin" : ""} />
                  <span>Refresh Groups</span>
                </button>
              </div>

              {/* Meta Templates Status Card */}
              <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '18px 24px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <CheckCircle2 size={18} color="#00a884" />
                    <span style={{ fontSize: '15px', fontWeight: 600, color: '#e9edef' }}>Meta Message Templates ({availableTemplates.length})</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => loadTemplates(selectedBrokerId)}
                    style={{ background: 'none', border: 'none', color: '#00a884', fontSize: '12px', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '4px' }}
                  >
                    <RefreshCw size={12} />
                    <span>{loadingTemplates ? 'Refreshing...' : 'Refresh Templates'}</span>
                  </button>
                </div>
                {availableTemplates.length === 0 ? (
                  <div style={{ fontSize: '13px', color: '#8696a0' }}>
                    {loadingTemplates ? 'Loading templates from Meta...' : 'No templates found yet on this WABA.'}
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '10px' }}>
                    {availableTemplates.map((tpl) => {
                      const st = String(tpl.status || '').toUpperCase();
                      const isApproved = st === 'APPROVED';
                      const isPending = st === 'PENDING';
                      const badgeBg = isApproved ? 'rgba(0, 168, 132, 0.15)' : isPending ? 'rgba(245, 158, 11, 0.15)' : 'rgba(239, 68, 68, 0.15)';
                      const badgeColor = isApproved ? '#00a884' : isPending ? '#f59e0b' : '#ef4444';
                      return (
                        <div key={tpl.id || tpl.name} style={{ display: 'flex', alignItems: 'center', gap: '10px', padding: '8px 12px', backgroundColor: '#202c33', borderRadius: '8px', border: '1px solid #2a3942' }}>
                          <span style={{ fontFamily: 'monospace', fontSize: '13px', color: '#e9edef', fontWeight: 600 }}>{tpl.name}</span>
                          <span style={{ fontSize: '11px', color: '#8696a0' }}>{tpl.category}</span>
                          <span style={{ fontSize: '11px', fontWeight: 600, padding: '2px 8px', borderRadius: '10px', backgroundColor: badgeBg, color: badgeColor }}>{st}</span>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Excel / CSV Template Broadcast Card */}
              <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '18px 24px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <Send size={18} color="#00a884" />
                    <span style={{ fontSize: '15px', fontWeight: 600, color: '#e9edef' }}>Excel / CSV Template Broadcast</span>
                  </div>
                  <span style={{ fontSize: '12px', color: '#8696a0' }}>Reads & deduplicates numbers from .xlsx / .csv (capped at 250/run)</span>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px' }}>
                  <div>
                    <label style={{ display: 'block', fontSize: '12px', color: '#8696a0', marginBottom: '6px' }}>Approved Template</label>
                    <select
                      value={excelTemplate}
                      onChange={(e) => setExcelTemplate(e.target.value)}
                      style={{ width: '100%', padding: '9px 12px', backgroundColor: '#202c33', color: '#e9edef', border: '1px solid #2a3942', borderRadius: '8px', fontSize: '13px' }}
                    >
                      {availableTemplates.filter(t => String(t.status || '').toUpperCase() === 'APPROVED').length === 0 ? (
                        <option value={excelTemplate}>{excelTemplate}</option>
                      ) : (
                        availableTemplates
                          .filter(t => String(t.status || '').toUpperCase() === 'APPROVED')
                          .map((tpl) => (
                            <option key={tpl.id || tpl.name} value={tpl.name}>
                              {tpl.name} ({tpl.category})
                            </option>
                          ))
                      )}
                    </select>
                  </div>

                  <div>
                    <label style={{ display: 'block', fontSize: '12px', color: '#8696a0', marginBottom: '6px' }}>Variable {'{{1}}'} (Optional)</label>
                    <input
                      type="text"
                      value={excelVar1}
                      onChange={(e) => setExcelVar1(e.target.value)}
                      placeholder="e.g. Carlsberg India Limited"
                      style={{ width: '100%', padding: '9px 12px', backgroundColor: '#202c33', color: '#e9edef', border: '1px solid #2a3942', borderRadius: '8px', fontSize: '13px', boxSizing: 'border-box' }}
                    />
                  </div>

                  <div>
                    <label style={{ display: 'block', fontSize: '12px', color: '#8696a0', marginBottom: '6px' }}>Variable {'{{2}}'} (Optional)</label>
                    <input
                      type="text"
                      value={excelVar2}
                      onChange={(e) => setExcelVar2(e.target.value)}
                      placeholder="Leave blank if 1 variable"
                      style={{ width: '100%', padding: '9px 12px', backgroundColor: '#202c33', color: '#e9edef', border: '1px solid #2a3942', borderRadius: '8px', fontSize: '13px', boxSizing: 'border-box' }}
                    />
                  </div>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px', paddingTop: '4px' }}>
                  <input
                    type="file"
                    accept=".xlsx,.csv"
                    onChange={(e) => setExcelFile(e.target.files?.[0] || null)}
                    style={{ color: '#e9edef', fontSize: '13px' }}
                  />
                  <button
                    type="button"
                    onClick={handleExcelBroadcast}
                    disabled={excelBroadcasting || !excelFile}
                    style={{
                      display: 'flex', alignItems: 'center', gap: '8px',
                      backgroundColor: excelFile && !excelBroadcasting ? '#00a884' : '#202c33',
                      color: excelFile && !excelBroadcasting ? '#ffffff' : '#8696a0',
                      border: 'none', borderRadius: '8px', padding: '10px 18px',
                      fontSize: '13px', fontWeight: 600,
                      cursor: excelFile && !excelBroadcasting ? 'pointer' : 'not-allowed',
                    }}
                  >
                    {excelBroadcasting ? (
                      <>
                        <Loader2 size={16} className="animate-spin" />
                        <span>Sending Excel Broadcast...</span>
                      </>
                    ) : (
                      <>
                        <Send size={16} />
                        <span>Send Excel Broadcast</span>
                      </>
                    )}
                  </button>
                </div>
              </div>

              {/* Broadcast Result Banner if available */}
              {broadcastResult && (
                <div style={{
                  backgroundColor: broadcastResult.failed_count === 0 ? 'rgba(0, 168, 132, 0.15)' : 'rgba(239, 68, 68, 0.15)',
                  border: `1px solid ${broadcastResult.failed_count === 0 ? '#00a884' : '#ef4444'}`,
                  borderRadius: '12px', padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: '8px'
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                      <Check size={20} color={broadcastResult.failed_count === 0 ? '#00a884' : '#ef4444'} />
                      <span style={{ fontSize: '15px', fontWeight: '600', color: '#e9edef' }}>
                        Broadcast {broadcastResult.status === 'completed' ? 'Completed' : 'Finished'}: {broadcastResult.sent_count} sent, {broadcastResult.failed_count} failed out of {broadcastResult.total_targets} total targets.
                      </span>
                    </div>
                    <button 
                      onClick={() => setBroadcastResult(null)}
                      style={{ background: 'none', border: 'none', color: '#8696a0', cursor: 'pointer', fontSize: '12px' }}
                    >
                      Dismiss
                    </button>
                  </div>
                  {broadcastResult.details && broadcastResult.details.length > 0 && (
                    <div style={{ maxHeight: '120px', overflowY: 'auto', fontSize: '12px', color: '#8696a0', display: 'flex', flexDirection: 'column', gap: '4px', marginTop: '4px' }}>
                      {broadcastResult.details.map((d, i) => (
                        <div key={i} style={{ display: 'flex', justifyContent: 'space-between', padding: '2px 0' }}>
                          <span>• {d.name} ({d.phone})</span>
                          <span style={{ color: d.status === 'sent' ? '#00a884' : '#ef4444', fontWeight: '500' }}>
                            {d.status === 'sent' ? 'Delivered' : `Failed: ${d.error || 'Network error'}`}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* 2-Column Grid */}
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '24px' }}>
                
                {/* Left Column: Template & Message Setup */}
                <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
                  
                  {/* Template Details Card */}
                  <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '20px' }}>
                    <h4 style={{ margin: '0 0 16px', fontSize: '15px', color: '#e9edef', display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <Layers size={16} color="#00a884" />
                      1. Message & Template Content
                    </h4>

                    <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
                      <div>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                          <label style={{ fontSize: '12px', color: '#8696a0' }}>
                            Target WhatsApp Flow (24h Interactive)
                          </label>
                          <button
                            type="button"
                            onClick={() => loadFlows(selectedBrokerId)}
                            style={{ background: 'none', border: 'none', color: '#00a884', fontSize: '11px', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '4px' }}
                          >
                            <RefreshCw size={11} />
                            <span>{loadingFlows ? 'Loading...' : 'Refresh Flows'}</span>
                          </button>
                        </div>
                        <select
                          value={campaignFlowId}
                          onChange={(e) => setCampaignFlowId(e.target.value)}
                          style={{
                            width: '100%', boxSizing: 'border-box', backgroundColor: '#202c33',
                            border: '1px solid #2a3942', borderRadius: '8px', padding: '10px 12px',
                            color: '#e9edef', fontSize: '13px', outline: 'none', marginBottom: '6px'
                          }}
                        >
                          {availableFlows.map(f => (
                            <option key={f.id} value={f.id}>
                              {f.name} ({f.status}) — {f.id}
                            </option>
                          ))}
                          {!availableFlows.some(f => String(f.id) === String(campaignFlowId)) && (
                            <option value={campaignFlowId}>Custom Flow — {campaignFlowId}</option>
                          )}
                        </select>
                        <input
                          type="text"
                          value={campaignFlowId}
                          onChange={(e) => setCampaignFlowId(e.target.value)}
                          placeholder="Or paste Flow ID manually"
                          style={{
                            width: '100%', boxSizing: 'border-box', backgroundColor: '#0b141a',
                            border: '1px solid #2a3942', borderRadius: '6px', padding: '7px 10px',
                            color: '#8696a0', fontSize: '12px', outline: 'none'
                          }}
                        />
                      </div>

                      <div>
                        <label style={{ display: 'block', fontSize: '12px', color: '#8696a0', marginBottom: '6px' }}>
                          Meta WhatsApp Template Name
                        </label>
                        <input
                          type="text"
                          value={campaignTemplate}
                          onChange={(e) => setCampaignTemplate(e.target.value)}
                          placeholder="e.g. ipo_order_flow_v1"
                          style={{
                            width: '100%', boxSizing: 'border-box', backgroundColor: '#202c33',
                            border: '1px solid #2a3942', borderRadius: '8px', padding: '10px 12px',
                            color: '#e9edef', fontSize: '13px', outline: 'none'
                          }}
                        />
                        <span style={{ fontSize: '11px', color: '#8696a0', marginTop: '4px', display: 'block' }}>
                          Must be approved with a <b>FLOW</b> CTA button in Meta Business Manager.
                        </span>
                      </div>

                      <div>
                        <label style={{ display: 'block', fontSize: '12px', color: '#8696a0', marginBottom: '6px' }}>
                          Card Header (Bold Headline)
                        </label>
                        <input
                          type="text"
                          value={campaignHeader}
                          onChange={(e) => setCampaignHeader(e.target.value)}
                          placeholder="e.g. 📈 DIKSHA POLYMERS - BUY ORDER OPEN"
                          style={{
                            width: '100%', boxSizing: 'border-box', backgroundColor: '#202c33',
                            border: '1px solid #2a3942', borderRadius: '8px', padding: '10px 12px',
                            color: '#e9edef', fontSize: '13px', outline: 'none'
                          }}
                        />
                      </div>

                      <div>
                        <label style={{ display: 'block', fontSize: '12px', color: '#8696a0', marginBottom: '6px' }}>
                          Card Body (Rates & Instructions)
                        </label>
                        <textarea
                          rows={4}
                          value={campaignBody}
                          onChange={(e) => setCampaignBody(e.target.value)}
                          placeholder="Retail Kostak: ₹1,200 | Subject To: ₹8,000&#10;Tap below to book your application quota:"
                          style={{
                            width: '100%', boxSizing: 'border-box', backgroundColor: '#202c33',
                            border: '1px solid #2a3942', borderRadius: '8px', padding: '10px 12px',
                            color: '#e9edef', fontSize: '13px', outline: 'none', resize: 'vertical'
                          }}
                        />
                      </div>

                      <div>
                        <label style={{ display: 'block', fontSize: '12px', color: '#8696a0', marginBottom: '6px' }}>
                          Flow Button CTA Label
                        </label>
                        <input
                          type="text"
                          value={campaignCta}
                          onChange={(e) => setCampaignCta(e.target.value)}
                          placeholder="Place IPO Order"
                          style={{
                            width: '100%', boxSizing: 'border-box', backgroundColor: '#202c33',
                            border: '1px solid #2a3942', borderRadius: '8px', padding: '10px 12px',
                            color: '#e9edef', fontSize: '13px', outline: 'none'
                          }}
                        />
                      </div>
                    </div>
                  </div>

                  {/* Live Phone Preview */}
                  <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '20px' }}>
                    <h4 style={{ margin: '0 0 14px', fontSize: '15px', color: '#e9edef', display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <Smartphone size={16} color="#00a884" />
                      Client WhatsApp Preview
                    </h4>
                    
                    <div style={{ backgroundColor: '#0b141a', borderRadius: '12px', padding: '16px', border: '1px solid #202c33' }}>
                      <div style={{
                        maxWidth: '280px', backgroundColor: '#202c33', borderRadius: '10px',
                        padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: '8px',
                        boxShadow: '0 2px 4px rgba(0,0,0,0.3)', borderLeft: '4px solid #00a884'
                      }}>
                        <div style={{ fontSize: '13px', fontWeight: 'bold', color: '#e9edef' }}>
                          {campaignHeader || '📈 IPO ORDER OPEN'}
                        </div>
                        <div style={{ fontSize: '12px', color: '#d1d7db', whiteSpace: 'pre-wrap', lineHeight: '1.4' }}>
                          {campaignBody || 'Tap the button below to book your application quota live:'}
                        </div>
                        <div style={{ fontSize: '10px', color: '#8696a0', textAlign: 'right' }}>
                          Instant Order Entry
                        </div>
                        <div style={{
                          borderTop: '1px solid #2a3942', paddingTop: '8px', marginTop: '2px',
                          display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '6px',
                          color: '#00a884', fontSize: '13px', fontWeight: '600'
                        }}>
                          <span>📝 {campaignCta || 'Place IPO Order'}</span>
                        </div>
                      </div>
                      <div style={{ fontSize: '11px', color: '#8696a0', marginTop: '12px', textAlign: 'center' }}>
                        Tapping this button triggers Meta's Flow API directly to your endpoint.
                      </div>
                    </div>
                  </div>

                </div>

                {/* Right Column: Broker & Group Multi-Select */}
                <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '20px', display: 'flex', flexDirection: 'column' }}>
                  
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
                    <h4 style={{ margin: 0, fontSize: '15px', color: '#e9edef', display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <Users size={16} color="#00a884" />
                      2. Select Target Broker Groups
                    </h4>
                    <span style={{ fontSize: '12px', backgroundColor: selectedGroupIds.length > 0 ? 'rgba(0, 168, 132, 0.2)' : '#202c33', color: selectedGroupIds.length > 0 ? '#00a884' : '#8696a0', padding: '2px 8px', borderRadius: '10px', fontWeight: '500' }}>
                      {selectedGroupIds.length} Selected
                    </span>
                  </div>

                  {/* Search and Action Bar */}
                  <div style={{ display: 'flex', gap: '8px', marginBottom: '12px' }}>
                    <div style={{ position: 'relative', flex: 1 }}>
                      <Search size={14} color="#8696a0" style={{ position: 'absolute', left: '10px', top: '10px' }} />
                      <input
                        type="text"
                        placeholder="Search groups or mobile numbers..."
                        value={groupSearch}
                        onChange={(e) => setGroupSearch(e.target.value)}
                        style={{
                          width: '100%', boxSizing: 'border-box', backgroundColor: '#202c33',
                          border: '1px solid #2a3942', borderRadius: '8px', padding: '8px 10px 8px 30px',
                          color: '#e9edef', fontSize: '12px', outline: 'none'
                        }}
                      />
                    </div>
                    <button
                      onClick={selectAllGroups}
                      style={{
                        backgroundColor: '#202c33', color: '#00a884', border: '1px solid #2a3942',
                        padding: '6px 12px', borderRadius: '8px', cursor: 'pointer', fontSize: '12px',
                        whiteSpace: 'nowrap'
                      }}
                    >
                      Select All ({filteredGroups.length})
                    </button>
                    <button
                      onClick={deselectAllGroups}
                      style={{
                        backgroundColor: '#202c33', color: '#8696a0', border: '1px solid #2a3942',
                        padding: '6px 12px', borderRadius: '8px', cursor: 'pointer', fontSize: '12px',
                        whiteSpace: 'nowrap'
                      }}
                    >
                      Clear
                    </button>
                  </div>

                  {/* Group List Scrollable Box */}
                  <div style={{
                    flex: 1, minHeight: '380px', maxHeight: '440px', overflowY: 'auto',
                    backgroundColor: '#0b141a', borderRadius: '8px', border: '1px solid #202c33',
                    padding: '8px', display: 'flex', flexDirection: 'column', gap: '4px'
                  }}>
                    {loadingGroups ? (
                      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', height: '200px', color: '#8696a0', gap: '8px' }}>
                        <Loader2 size={24} className="animate-spin" color="#00a884" />
                        <span style={{ fontSize: '13px' }}>Loading groups...</span>
                      </div>
                    ) : filteredGroups.length === 0 ? (
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '200px', color: '#8696a0', fontSize: '13px' }}>
                        No groups found matching "{groupSearch}"
                      </div>
                    ) : (
                      filteredGroups.map(g => {
                        const isSelected = selectedGroupIds.includes(g.id);
                        return (
                          <div
                            key={g.id}
                            onClick={() => toggleGroupSelection(g.id)}
                            style={{
                              display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                              padding: '8px 10px', borderRadius: '6px', cursor: 'pointer',
                              backgroundColor: isSelected ? 'rgba(0, 168, 132, 0.12)' : '#111b21',
                              border: isSelected ? '1px solid rgba(0, 168, 132, 0.4)' : '1px solid transparent',
                              transition: 'all 0.15s'
                            }}
                          >
                            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                              {isSelected ? (
                                <CheckSquare size={16} color="#00a884" />
                              ) : (
                                <Square size={16} color="#8696a0" />
                              )}
                              <span style={{ fontSize: '13px', fontWeight: isSelected ? '600' : '400', color: isSelected ? '#e9edef' : '#d1d7db' }}>
                                {g.name}
                              </span>
                            </div>
                            <span style={{ fontSize: '12px', color: '#8696a0', fontFamily: 'monospace' }}>
                              +91 {g.mobile}
                            </span>
                          </div>
                        );
                      })
                    )}
                  </div>

                  {/* Launch Broadcast Button */}
                  <div style={{ marginTop: '16px', paddingTop: '16px', borderTop: '1px solid #222e35' }}>
                    <button
                      onClick={handleBroadcastCampaign}
                      disabled={broadcasting || selectedGroupIds.length === 0}
                      style={{
                        width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px',
                        backgroundColor: selectedGroupIds.length > 0 ? '#00a884' : '#202c33',
                        color: selectedGroupIds.length > 0 ? '#ffffff' : '#8696a0',
                        border: 'none', borderRadius: '8px', padding: '12px 18px',
                        fontSize: '14px', fontWeight: '600',
                        cursor: selectedGroupIds.length > 0 && !broadcasting ? 'pointer' : 'not-allowed',
                        transition: 'background-color 0.2s',
                        boxShadow: selectedGroupIds.length > 0 ? '0 2px 8px rgba(0, 168, 132, 0.3)' : 'none'
                      }}
                    >
                      {broadcasting ? (
                        <>
                          <Loader2 size={18} className="animate-spin" />
                          <span>Broadcasting to {selectedGroupIds.length} groups...</span>
                        </>
                      ) : (
                        <>
                          <Send size={18} />
                          <span>Launch Broadcast ({selectedGroupIds.length} Groups)</span>
                        </>
                      )}
                    </button>
                  </div>

                </div>

              </div>

            </div>
          ) : activeTab === 'coexistence' ? (
            <div style={{ maxWidth: '960px', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: '24px' }}>
              
              {/* Header Card */}
              <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '24px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '8px' }}>
                  <div style={{ width: '40px', height: '40px', borderRadius: '10px', backgroundColor: 'rgba(0,168,132,0.15)', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#00a884' }}>
                    <Smartphone size={22} />
                  </div>
                  <div>
                    <h2 style={{ margin: 0, fontSize: '20px', fontWeight: 600, color: '#e9edef' }}>WhatsApp Business &amp; Cloud API Coexistence</h2>
                    <p style={{ margin: '4px 0 0', fontSize: '13px', color: '#8696a0' }}>
                      Pair your physical mobile phone's WhatsApp Business app with the Cloud API to run interactive IPO Flows &amp; campaigns on the exact same number.
                    </p>
                  </div>
                </div>
              </div>

              {/* Status Alert if any */}
              {fbStatus && (
                <div style={{
                  padding: '16px 20px',
                  borderRadius: '10px',
                  backgroundColor: fbStatus.type === 'success' ? 'rgba(0,168,132,0.15)' : fbStatus.type === 'error' ? 'rgba(234,67,53,0.15)' : '#202c33',
                  border: `1px solid ${fbStatus.type === 'success' ? '#00a884' : fbStatus.type === 'error' ? '#ea4335' : '#374248'}`,
                  color: fbStatus.type === 'success' ? '#00a884' : fbStatus.type === 'error' ? '#ea4335' : '#e9edef',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '12px'
                }}>
                  {fbStatus.type === 'success' ? <CheckCircle2 size={20} /> : <AlertCircle size={20} />}
                  <span style={{ fontSize: '14px', fontWeight: 500 }}>{fbStatus.message}</span>
                </div>
              )}

              {/* Grid: Credentials & Setup */}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: '24px' }}>
                
                {/* Left Card: Account & Number Details */}
                <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '24px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', borderBottom: '1px solid #202c33', paddingBottom: '12px' }}>
                    <span style={{ fontSize: '15px', fontWeight: 600, color: '#e9edef' }}>Verified Meta Configuration</span>
                    <span style={{ fontSize: '11px', padding: '2px 8px', borderRadius: '10px', backgroundColor: 'rgba(0,168,132,0.2)', color: '#00a884', fontWeight: 600 }}>
                      Approved
                    </span>
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', fontSize: '13px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', padding: '8px 12px', backgroundColor: '#202c33', borderRadius: '8px' }}>
                      <span style={{ color: '#8696a0' }}>Parent Business Portfolio:</span>
                      <strong style={{ color: '#e9edef' }}>IPO Utility (1462677382669070)</strong>
                    </div>

                    <div style={{ display: 'flex', justifyContent: 'space-between', padding: '8px 12px', backgroundColor: '#202c33', borderRadius: '8px' }}>
                      <span style={{ color: '#8696a0' }}>Approved Meta App:</span>
                      <strong style={{ color: '#00a884' }}>IPO Utility (1808436580366942)</strong>
                    </div>

                    <div style={{ display: 'flex', justifyContent: 'space-between', padding: '8px 12px', backgroundColor: '#202c33', borderRadius: '8px' }}>
                      <span style={{ color: '#8696a0' }}>Configuration ID:</span>
                      <span style={{ fontFamily: 'monospace', color: '#e9edef' }}>3467519410372588</span>
                    </div>

                    <div style={{ display: 'flex', justifyContent: 'space-between', padding: '8px 12px', backgroundColor: '#202c33', borderRadius: '8px' }}>
                      <span style={{ color: '#8696a0' }}>Target Mobile Number:</span>
                      <strong style={{ color: '#00a884', fontSize: '14px' }}>{connectedAccount?.display_phone_number || '+91 97278 88653'}</strong>
                    </div>

                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 12px', backgroundColor: '#202c33', borderRadius: '8px' }}>
                      <span style={{ color: '#8696a0' }}>WhatsApp Manager Status:</span>
                      {connectedAccount ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12px', padding: '3px 10px', borderRadius: '12px', backgroundColor: 'rgba(0,168,132,0.15)', color: '#00a884', fontWeight: 600 }}>
                          <span style={{ width: '6px', height: '6px', borderRadius: '50%', backgroundColor: '#00a884' }}></span>
                          Connected (WABA {connectedAccount.waba_id})
                        </span>
                      ) : (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12px', padding: '3px 10px', borderRadius: '12px', backgroundColor: 'rgba(245,158,11,0.15)', color: '#f59e0b', fontWeight: 600 }}>
                          <span style={{ width: '6px', height: '6px', borderRadius: '50%', backgroundColor: '#f59e0b' }}></span>
                          Offline (Awaiting QR Scan)
                        </span>
                      )}
                    </div>
                  </div>

                  <a
                    href={connectedAccount?.waba_id ? `https://business.facebook.com/latest/whatsapp_manager/phone_numbers/?asset_id=${connectedAccount.waba_id}` : 'https://business.facebook.com/latest/whatsapp_manager/phone_numbers/?business_id=1462677382669070'}
                    target="_blank"
                    rel="noopener noreferrer"
                    style={{
                      marginTop: 'auto',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: '8px',
                      padding: '10px',
                      backgroundColor: 'transparent',
                      border: '1px solid #374248',
                      borderRadius: '8px',
                      color: '#8696a0',
                      textDecoration: 'none',
                      fontSize: '13px'
                    }}
                  >
                    <span>Inspect Number in WhatsApp Manager</span>
                    <ExternalLink size={14} />
                  </a>
                </div>

                {/* Right Card: QR Scan & Connection Trigger */}
                <div style={{ backgroundColor: '#111b21', borderRadius: '12px', border: '1px solid #222e35', padding: '24px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
                  <div style={{ borderBottom: '1px solid #202c33', paddingBottom: '12px' }}>
                    <span style={{ fontSize: '15px', fontWeight: 600, color: '#e9edef' }}>Establish Coexistence Connection</span>
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: '14px', fontSize: '13px', color: '#d1d7db', lineHeight: '1.5' }}>
                    <div style={{ display: 'flex', gap: '10px' }}>
                      <span style={{ width: '22px', height: '22px', borderRadius: '50%', backgroundColor: '#202c33', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: '11px', color: '#00a884', flexShrink: 0 }}>1</span>
                      <span>Click the button below to launch Meta's official Embedded Signup window.</span>
                    </div>
                    <div style={{ display: 'flex', gap: '10px' }}>
                      <span style={{ width: '22px', height: '22px', borderRadius: '50%', backgroundColor: '#202c33', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: '11px', color: '#00a884', flexShrink: 0 }}>2</span>
                      <span>Select <strong>ADwealth Pvt Ltd / IPO Utility</strong> and confirm permissions.</span>
                    </div>
                    <div style={{ display: 'flex', gap: '10px' }}>
                      <span style={{ width: '22px', height: '22px', borderRadius: '50%', backgroundColor: '#202c33', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: '11px', color: '#00a884', flexShrink: 0 }}>3</span>
                      <span>Meta will generate a <strong>QR Code</strong> on your screen.</span>
                    </div>
                    <div style={{ display: 'flex', gap: '10px' }}>
                      <span style={{ width: '22px', height: '22px', borderRadius: '50%', backgroundColor: '#202c33', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: '11px', color: '#00a884', flexShrink: 0 }}>4</span>
                      <span>Open <strong>WhatsApp Business</strong> on phone (<strong style={{ color: '#00a884' }}>+91 97278 88653</strong>) &rarr; <strong>Settings &rarr; Linked Devices &rarr; Link a Device</strong> &rarr; Scan the QR!</span>
                    </div>
                  </div>

                  <div style={{ marginTop: 'auto', paddingTop: '16px' }}>
                    <button
                      type="button"
                      onClick={handleLaunchCoexistence}
                      disabled={connectingFB}
                      style={{
                        width: '100%',
                        padding: '14px',
                        backgroundColor: connectingFB ? '#202c33' : '#00a884',
                        color: connectingFB ? '#8696a0' : '#111b21',
                        border: 'none',
                        borderRadius: '8px',
                        fontWeight: 700,
                        fontSize: '15px',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        gap: '10px',
                        cursor: connectingFB ? 'not-allowed' : 'pointer',
                        boxShadow: '0 4px 14px rgba(0, 168, 132, 0.25)',
                        transition: 'all 0.2s ease'
                      }}
                    >
                      {connectingFB ? (
                        <>
                          <Loader2 size={20} className="animate-spin" />
                          <span>Opening Meta Popup...</span>
                        </>
                      ) : (
                        <>
                          <QrCode size={20} />
                          <span>🚀 Connect WhatsApp Business (Scan QR)</span>
                        </>
                      )}
                    </button>
                    <a
                      href="https://business.facebook.com/messaging/whatsapp/onboard/?app_id=1808436580366942&config_id=3467519410372588&extras=%7B%22version%22%3A%22v4%22%2C%22sessionInfoVersion%22%3A%223%22%2C%22featureType%22%3A%22whatsapp_business_app_onboarding%22%7D"
                      target="_blank"
                      rel="noopener noreferrer"
                      style={{
                        marginTop: '10px',
                        width: '100%',
                        padding: '12px',
                        backgroundColor: '#202c33',
                        color: '#00a884',
                        border: '1px solid #00a884',
                        borderRadius: '8px',
                        fontWeight: 600,
                        fontSize: '14px',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        gap: '8px',
                        textDecoration: 'none',
                        cursor: 'pointer'
                      }}
                    >
                      <ExternalLink size={16} />
                      <span>🌐 Open Meta-Hosted Onboarding in New Tab</span>
                    </a>
                    <p style={{ margin: '8px 0 0', textAlign: 'center', fontSize: '11px', color: '#8696a0' }}>
                      Uses official Meta Hosted URL &amp; Configuration 3467519410372588
                    </p>
                  </div>
                </div>

              </div>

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
