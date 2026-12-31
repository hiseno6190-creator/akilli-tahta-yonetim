import ImagingPage from './ImagingPage';
import { useEffect, useMemo, useRef, useState } from 'react';
import AgentEnrollmentModal from './AgentEnrollmentModal';
import AgentHealthPanel from './AgentHealthPanel';
import {
  LayoutDashboard,
  Monitor,
  HardDrive,
  Settings,
  Search,
  Bell,
  Wifi,
  Plus,
  RefreshCw,
  ShieldCheck,
  Download,
  Upload,
  Pencil,
  X,
  Server,
  KeyRound,
  Power,
  PowerOff,
  RotateCw,
} from 'lucide-react';

const API_URL = import.meta.env.VITE_API_URL || (import.meta.env.DEV ? 'http://127.0.0.1:8000' : window.location.origin);
let activeAdminToken = '';

type Board = {
  telemetry?: {
    cpu_percent: number; ram_percent: number; disk_percent: number;
    ram_gib: number; disk_gib: number; os_release: string; ahenk?: string;
    device_type?: string | null; device_type_confidence?: string | null;
    device_type_evidence?: string[]; hardware_vendor?: string | null;
    hardware_model?: string | null; os_codename?: string | null;
  } | null;
  floor?: string | null;
  classroom?: string | null;
  id: number;
  mac_address: string;
  board_name: string;
  ip_address: string | null;
  operating_system: string | null;
  agent_version: string | null;
  status: string;
  agent_configured: boolean;
  registered_at: string;
  last_seen: string | null;
};

type BoardForm = {
  floor: string;
  classroom: string;
  mac_address: string;
  board_name: string;
  ip_address: string;
  operating_system: string;
  agent_version: string;
};

type LocalNetwork = {
  interface: string;
  ip_address: string;
  network: string;
  netmask: string;
};

type ScannedDevice = {
  ip_address: string;
  mac_address: string | null;
  responds_to_ping: boolean;
};

const emptyForm: BoardForm = {
  floor: "", classroom: "",
  mac_address: '',
  board_name: '',
  ip_address: '',
  operating_system: '',
  agent_version: '',
};

async function apiRequest(path: string, options: RequestInit = {}) {
  const headers = new Headers(options.headers);

  if (activeAdminToken) {
    headers.set('Authorization', `Bearer ${activeAdminToken}`);
  }

  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let message = `İstek başarısız: ${response.status}`;

    try {
      const data = await response.json();
      message = data.detail || message;
    } catch {
      // Yanıt JSON değilse varsayılan hata mesajı kullanılır.
    }

    throw new Error(message);
  }

  return response.json();
}

function App() {
  const [theme, setTheme] = useState(() => localStorage.getItem('board-theme') || 'light');
  const [floorFilter, setFloorFilter] = useState('');
  const [classFilter, setClassFilter] = useState('');
  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('board-theme', theme); }, [theme]);
  const [boards, setBoards] = useState<Board[]>([]);
  const [loading, setLoading] = useState(false);
  const [adminTokenInput, setAdminTokenInput] = useState('');
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [serverIps, setServerIps] = useState<string[]>([]);
  const [apiOnline, setApiOnline] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [search, setSearch] = useState('');
  const [showForm, setShowForm] = useState(false);
  const [editingBoard, setEditingBoard] = useState<Board | null>(null);
  const [agentBoard, setAgentBoard] = useState<Board | null>(null);
  const [form, setForm] = useState<BoardForm>(emptyForm);
  const [saving, setSaving] = useState(false);
  const [activePage, setActivePage] = useState('overview');
  
  const [localNetworks, setLocalNetworks] = useState<LocalNetwork[]>([]);
  const [selectedNetwork, setSelectedNetwork] = useState('');
  const [scanResults, setScanResults] = useState<ScannedDevice[]>([]);
  const [scanning, setScanning] = useState(false);
  const [selectedBoardIds, setSelectedBoardIds] = useState<number[]>([]);
  const [showBulkRestartInfo, setShowBulkRestartInfo] = useState(false);
  const selectAllCheckboxRef = useRef<HTMLInputElement>(null);

  

function toggleBoardSelection(boardId: number) {
  setSelectedBoardIds((current) =>
    current.includes(boardId)
      ? current.filter((id) => id !== boardId)
      : [...current, boardId]
  );
}

function toggleAllBoards() {
  const visibleIds = filteredBoards.map((board) => board.id);
  const allSelected = visibleIds.every((id) =>
    selectedBoardIds.includes(id)
  );

  setSelectedBoardIds((current) =>
    allSelected
      ? current.filter((id) => !visibleIds.includes(id))
      : [...new Set([...current, ...visibleIds])]
  );
}
  
  const [operationHistory, setOperationHistory] = useState('');
  const [wolEnabled, setWolEnabled] = useState(false);
  const [wolLoading, setWolLoading] = useState(false);
  const [wolSaving, setWolSaving] = useState(false);
  const [powerBusy, setPowerBusy] = useState(false);

  async function loadWolSetting() {
    setWolLoading(true);
    try {
      const setting = await apiRequest('/settings/wol');
      setWolEnabled(Boolean(setting.enabled));
    } catch (e) {
      setError(String(e));
    } finally {
      setWolLoading(false);
    }
  }

  async function saveWolSetting(enabled: boolean) {
    setWolSaving(true);
    setError('');
    try {
      const setting = await apiRequest('/settings/wol', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled }),
      });
      setWolEnabled(Boolean(setting.enabled));
      setSuccess(enabled
        ? 'Wake-on-LAN sunucuda etkinleştirildi. Tahtanın açılacağı henüz doğrulanmış değildir.'
        : 'Wake-on-LAN devre dışı bırakıldı.');
    } catch (e) {
      setError(String(e));
    } finally {
      setWolSaving(false);
    }
  }

  useEffect(() => {
    if (isAuthenticated && activePage === 'settings') loadWolSetting();
  }, [isAuthenticated, activePage]);
  async function powerAction(action: string) {
    if (!selectedBoardIds.length) { setError('Önce tahta seçin.'); return; }
    const actionNames: Record<string, string> = {
      wake: 'açma (Wake-on-LAN)',
      shutdown: 'kapatma',
      restart: 'yeniden başlatma',
    };
    if (!window.confirm(`${selectedBoardIds.length} tahta için ${actionNames[action] || action} işlemi onaylansın mı?`)) return;
    setPowerBusy(true);
    setError('');
    setSuccess('');
    try {
      const result = await apiRequest('/operations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ devices: selectedBoardIds, action }),
      });
      setSuccess(action === 'wake'
        ? `Wake-on-LAN paketi ${result.count} tahta için gönderildi. Bu, tahtanın açıldığını garanti etmez.`
        : 'Komut kuyruğa alındı. Tahtanın komutu alıp uygulaması bekleniyor.');
    } catch (e) {
      setError(String(e));
    } finally {
      setPowerBusy(false);
    }
  }
  async function loadOperations() {
    try { setOperationHistory(JSON.stringify(await apiRequest('/operations'), null, 2)); }
    catch(e) { setError(String(e)); }
  }
  const fileInputRef = useRef<HTMLInputElement>(null);

  async function loadBoards() {
    setLoading(true);
    setError('');

    try {
      const data = await apiRequest('/devices');
      setBoards(data);
setSelectedBoardIds((current) =>
  current.filter((id) =>
    data.some((board: Board) => board.id === id)
  )
);
      setApiOnline(true);
    } catch (err) {
      setApiOnline(false);
      setError(
        err instanceof Error
          ? err.message
          : 'Sunucuya bağlanılamadı.'
      );
    } finally {
      setLoading(false);
    }
  }

  async function loadLocalNetworks() {
    setError('');
    setLocalNetworks([]);
    setSelectedNetwork('');

    try {
      const data = await apiRequest('/network/interfaces');
      const networks: LocalNetwork[] = data.networks || [];

      setLocalNetworks(networks);

      if (networks.length > 0) {
        setSelectedNetwork(networks[0].network);
      } else {
        setError('Bu bilgisayarda taranabilecek yerel ağ bulunamadı.');
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Yerel ağlar yüklenemedi.'
      );
    }
  }

  async function scanLocalNetwork() {
    if (!selectedNetwork) {
      setError('Önce taranacak ağı seçin.');
      return;
    }

    setScanning(true);
    setError('');
    setScanResults([]);

    try {
      const data = await apiRequest('/network/scan', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          network: selectedNetwork,
        }),
      });

      setScanResults(data.devices || []);
      setSuccess(
        `Tarama tamamlandı. ${data.found_count || 0} cihaz bulundu.`
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Ağ taraması başarısız oldu.'
      );
    } finally {
      setScanning(false);
    }
  }

  async function connectAdmin(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const token = adminTokenInput.trim();

    if (!token) {
      setError('Yönetici anahtarını girin.');
      return;
    }

    setLoading(true);
    setError('');
    setSuccess('');

    activeAdminToken = token;

    try {
      const data = await apiRequest('/devices');

      setBoards(data);
setSelectedBoardIds((current) =>
  current.filter((id) =>
    data.some((board: Board) => board.id === id)
  )
);
      setApiOnline(true);
      setIsAuthenticated(true);
      setAdminTokenInput('');
    } catch (err) {
      activeAdminToken = '';
      setIsAuthenticated(false);
      setApiOnline(false);
      setError(
        err instanceof Error
          ? err.message
          : 'Yönetici girişi başarısız.'
      );
    } finally {
      setLoading(false);
    }
    }

  useEffect(() => {
    if (!isAuthenticated) return;
    let stopped = false;
    apiRequest('/network/interfaces')
      .then((data) => {
        if (!stopped) {
          const ips: string[] = (data.networks || [])
            .map((item: LocalNetwork): string => item.ip_address)
            .filter((ip: string): ip is string => Boolean(ip));
          setServerIps(Array.from(new Set<string>(ips)));
        }
      })
      .catch(() => {
        if (!stopped) setServerIps([]);
      });
    return () => { stopped = true; };
  }, [isAuthenticated]);

  useEffect(() => {
    if (!isAuthenticated) return;
    let stopped = false;
    let busy = false;
    const refresh = async () => {
      if (busy || stopped) return;
      busy = true;
      try {
        const data = await apiRequest('/devices');
        if (!stopped) { setBoards(data); setApiOnline(true); }
      } catch {
        if (!stopped) setApiOnline(false);
      } finally { busy = false; }
    };
    const timer = window.setInterval(refresh, 15000);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [isAuthenticated]);

  const filteredBoards = useMemo(() => {
    const query = search.trim().toLocaleLowerCase('tr-TR');

    const grouped = boards.filter(b => (!floorFilter || b.floor === floorFilter) && (!classFilter || b.classroom === classFilter));
    if (!query) return grouped;

    return grouped.filter((board) =>
      [
        board.board_name, board.floor || "", board.classroom || "",
        board.mac_address,
        board.ip_address || '',
        board.operating_system || '',
      ]
        .join(' ')
        .toLocaleLowerCase('tr-TR')
        .includes(query)
    );
  }, [boards, search, floorFilter, classFilter]);
 const allVisibleBoardsSelected =
  filteredBoards.length > 0 &&
  filteredBoards.every((board) =>
    selectedBoardIds.includes(board.id)
  );

  const someVisibleBoardsSelected =
  filteredBoards.some((board) =>
    selectedBoardIds.includes(board.id)
  ) && !allVisibleBoardsSelected;

useEffect(() => {
  if (selectAllCheckboxRef.current) {
    selectAllCheckboxRef.current.indeterminate =
      someVisibleBoardsSelected;
  }
}, [someVisibleBoardsSelected]);
  function openNewForm(device?: ScannedDevice) {
  setEditingBoard(null);
  setForm({
    ...emptyForm,
    mac_address: device?.mac_address || '',
    ip_address: device?.ip_address || '',
  });
  setError('');
  setSuccess('');
  setShowForm(true);
}

  function openEditForm(board: Board) {
    setEditingBoard(board);
    setForm({
      floor: board.floor || "", classroom: board.classroom || "",
      mac_address: board.mac_address,
      board_name: board.board_name,
      ip_address: board.ip_address || '',
      operating_system: board.operating_system || '',
      agent_version: board.agent_version || '',
    });
    setError('');
    setSuccess('');
    setShowForm(true);
  }

  async function saveBoard(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError('');
    setSuccess('');

    try {
      if (editingBoard) {
        await apiRequest(`/devices/${editingBoard.id}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            board_name: form.board_name,
            floor: form.floor || null, classroom: form.classroom || null,
            ip_address: form.ip_address || null,
            operating_system: form.operating_system || null,
            agent_version: form.agent_version || null,
          }),
        });

        setSuccess('Tahta bilgileri güncellendi.');
      } else {
        await apiRequest('/devices', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            mac_address: form.mac_address,
            board_name: form.board_name,
            floor: form.floor || null, classroom: form.classroom || null,
            ip_address: form.ip_address || null,
            operating_system: form.operating_system || null,
            agent_version: form.agent_version || null,
          }),
        });

        setSuccess('Yeni tahta başarıyla kaydedildi.');
      }

      setShowForm(false);
      setForm(emptyForm);
      await loadBoards();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Kayıt işlemi başarısız.'
      );
    } finally {
      setSaving(false);
    }
  }

  async function downloadBackup() {
    setError('');
    setSuccess('');

    try {
      const data = await apiRequest('/devices/backup');
      const blob = new Blob(
        [JSON.stringify(data, null, 2)],
        { type: 'application/json' }
      );

      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `tahta-yedegi-${new Date().toISOString().slice(0, 10)}.json`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);

      setSuccess('Tahta yedeği indirildi.');
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Yedek oluşturulamadı.'
      );
    }
  }

  async function restoreBackup(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];

    if (!file) return;

    setError('');
    setSuccess('');

    try {
      const content = await file.text();
      const backup = JSON.parse(content);

      if (!window.confirm(
        'Yedekteki tahta adları MAC adreslerine göre mevcut kayıtlarla eşleştirilecek. Devam edilsin mi?'
      )) {
        event.target.value = '';
        return;
      }

      const result = await apiRequest('/devices/restore', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(backup),
      });

      setSuccess(
        `Geri yükleme tamamlandı. Güncellenen: ${result.updated}, eşleşmeyen: ${result.not_found}.`
      );

      await loadBoards();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Yedek dosyası okunamadı veya geçersiz.'
      );
    } finally {
      event.target.value = '';
    }
  }

  const onlineCount = boards.filter(
    (board) => board.status === 'online'
  ).length;
  if (!isAuthenticated) {
    return (
      <div
        style={{
          minHeight: '100vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: '20px',
          background: '#f1f5f9',
        }}
      >
        <form
          onSubmit={connectAdmin}
          style={{
            width: '100%',
            maxWidth: '400px',
            padding: '32px',
            background: '#ffffff',
            borderRadius: '16px',
            boxShadow: '0 10px 35px rgba(0,0,0,0.08)',
          }}
        >
          <div style={{ textAlign: 'center', marginBottom: '28px' }}>
            <Monitor size={48} color="#2563eb" />
            <h2>Akıllı Tahta Yönetimi</h2>
            <p>Devam etmek için yönetici anahtarınızı girin.</p>
          </div>

          <label style={{ display: 'block', marginBottom: '10px' }}>
            Yönetici anahtarı
          </label>

          <input
            type="password"
            value={adminTokenInput}
            onChange={(event) => setAdminTokenInput(event.target.value)}
            placeholder="Yönetici anahtarını girin"
            autoComplete="current-password"
            required
            style={{
              width: '100%',
              padding: '13px',
              border: '1px solid #cbd5e1',
              borderRadius: '8px',
              marginBottom: '16px',
              boxSizing: 'border-box',
            }}
          />

          {error && (
            <p style={{ color: '#dc2626', marginBottom: '14px' }}>
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={loading}
            style={{
              width: '100%',
              padding: '13px',
              border: 'none',
              borderRadius: '8px',
              background: '#2563eb',
              color: '#ffffff',
              fontWeight: 'bold',
              cursor: 'pointer',
            }}
          >
            {loading ? 'Bağlanılıyor...' : 'Giriş Yap'}
          </button>
        </form>
      </div>
    );
  }
  return (
    <div className="app-container">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">
            <Monitor size={25} />
          </div>
          <div>
            <h2>Akıllı Tahta</h2>
            <span>Yönetim Sistemi</span>
          </div>
        </div>

        <div className="menu-label">YÖNETİM</div>

        
        <nav>
          <a href="#" className={`menu-item ${activePage === 'overview' ? 'active' : ''}`} onClick={(event) => { event.preventDefault(); setActivePage('overview'); }}>
            <LayoutDashboard size={19} />
            <span>Genel Bakış</span>
          </a>
          <a href="#" className={`menu-item ${activePage === 'boards' ? 'active' : ''}`} onClick={(event) => { event.preventDefault(); setActivePage('boards'); }}>
            <Monitor size={19} />
            <span>Akıllı Tahtalar</span>
          </a>
          <a href="#" className={`menu-item ${activePage === 'imaging' ? 'active' : ''}`} onClick={(event) => { event.preventDefault(); setActivePage('imaging'); }}>
            <HardDrive size={19} />
            <span>İmaj Yönetimi</span>
          </a>
          <a href="#" className={`menu-item ${activePage === 'network' ? 'active' : ''}`} onClick={(event) => { event.preventDefault(); setActivePage('network'); }}>
            <Wifi size={19} />
            <span>Ağ Durumu</span>
          </a>
          <a href="#" className={`menu-item ${activePage === 'security' ? 'active' : ''}`} onClick={(event) => { event.preventDefault(); setActivePage('security'); }}>
            <ShieldCheck size={19} />
            <span>Güvenlik</span>
          </a>
        </nav>

        <div className="sidebar-bottom">
          <a href="#" className={`menu-item ${activePage === 'settings' ? 'active' : ''}`} onClick={(event) => { event.preventDefault(); setActivePage('settings'); }}>
            <Settings size={19} />
            <span>Ayarlar</span>
          </a>
          <div className="version">Sürüm 0.5.0</div>
        </div>

      </aside>

      <main className="main-content">
        <section className="power-toolbar" aria-label="Tahta güç işlemleri">
          <div className="power-toolbar-heading">
            <div>
              <strong>Tahta işlemleri</strong>
              <span>{selectedBoardIds.length ? `${selectedBoardIds.length} tahta seçili` : 'İşlem için önce tahta seçin'}</span>
            </div>
            <button className="power-button power-history" onClick={loadOperations}>İşlem kayıtları</button>
          </div>
          <div className="power-toolbar-buttons">
            <button className="power-button power-wake" onClick={() => powerAction('wake')} disabled={!selectedBoardIds.length || powerBusy || !wolEnabled} title={!wolEnabled ? 'Ayarlar bölümünden Wake-on-LAN etkinleştirilmelidir' : 'Seçili tahtalara Wake-on-LAN paketi gönder'}>
              <Power size={17} /> {powerBusy ? 'İşleniyor...' : 'Aç'}
            </button>
            <button className="power-button power-shutdown" onClick={() => powerAction('shutdown')} disabled={!selectedBoardIds.length || powerBusy}>
              <PowerOff size={17} /> Kapat
            </button>
            <button className="power-button power-restart" onClick={() => powerAction('restart')} disabled={!selectedBoardIds.length || powerBusy}>
              <RotateCw size={17} /> Yeniden başlat
            </button>
          </div>
          {!wolEnabled && <small className="power-hint">Wake-on-LAN kapalı. Açmak için Ayarlar bölümünü kullanın.</small>}
        </section>
        {operationHistory && <section className="operation-history"><div><strong>Son işlemler (JSON)</strong><button className="secondary-button" onClick={() => setOperationHistory('')}>Kapat</button></div><pre>{operationHistory}</pre></section>}

        <header className="topbar">
          <div>
            
            <h1>
              {activePage === 'overview' ? 'Genel Bakış' :
               activePage === 'boards' ? 'Akıllı Tahtalar' :
               activePage === 'imaging' ? 'İmaj Yönetimi' :
               activePage === 'network' ? 'Ağ Durumu' :
               activePage === 'security' ? 'Güvenlik' : 'Ayarlar'}
            </h1>
            <p>
              {activePage === 'overview' ? 'Akıllı tahta yönetim merkezine hoş geldiniz.' :
               activePage === 'boards' ? 'Kayıtlı akıllı tahtalarınızı yönetin.' :
               activePage === 'imaging' ? 'Tahta imajlarını yönetin.' :
               activePage === 'network' ? 'Yerel ağınızı tarayın ve bağlı cihazları görüntüleyin.' :
               activePage === 'security' ? 'Sistem güvenlik ayarlarını yönetin.' : 'Uygulama ayarlarını düzenleyin.'}
            </p>

          </div>

          <div className="topbar-actions">
            <button className="secondary-button" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>{theme === "dark" ? "☀ Açık tema" : "☾ Koyu tema"}</button>
            <div className={`api-indicator ${apiOnline ? 'connected' : 'disconnected'}`}>
              <Server size={16} />
              {apiOnline ? 'API bağlı' : 'API bağlantısı yok'}
            </div>

            <button className="icon-button" aria-label="Bildirimler">
              <Bell size={20} />
            </button>

            <div className="admin-profile">
              <div className="avatar">Y</div>
              <div>
                <strong>Yönetici</strong>
                <span>{serverIps.length ? `Sunucu IP: ${serverIps.join(' · ')}` : 'Sunucu IP bilgisi alınamadı'}</span>
              </div>
            </div>
          </div>
        </header>

        <section className="dashboard-content">
                    {activePage === 'settings' ? (
  <div className="settings-grid">
    <section className="table-card settings-card">
      <div className="settings-card-title">
        <div>
          <h2>Wake-on-LAN (Uzaktan Açma)</h2>
          <p>Sunucunun seçilen tahtalara ağ üzerinden açma paketi göndermesine izin verir.</p>
        </div>
        <span className={wolEnabled ? 'settings-status enabled' : 'settings-status disabled'}>
          {wolEnabled ? 'Etkin' : 'Kapalı'}
        </span>
      </div>
      <div className="settings-explanation">
        <strong>Güvenlik ve çalışma koşulları</strong>
        <ul>
          <li>Bu ayar yalnızca Windows yönetim sunucusunun Wake-on-LAN paketi göndermesine izin verir.</li>
          <li>Tahtanın BIOS/UEFI ve ağ kartında Wake-on-LAN desteği açık olmalıdır.</li>
          <li>Sunucu ile tahta aynı uygun yayın alanında olmalı; ağ cihazları paketi engellememelidir.</li>
          <li>Etkinleştirmek tahtanın kesin açılacağı anlamına gelmez. İlk denemeyi tek tahtada yapın.</li>
        </ul>
      </div>
      <div className="settings-actions">
        <button className={wolEnabled ? 'power-button power-shutdown' : 'power-button power-wake'} onClick={() => saveWolSetting(!wolEnabled)} disabled={wolLoading || wolSaving}>
          <Power size={17} />
          {wolSaving ? 'Kaydediliyor...' : wolEnabled ? 'Wake-on-LAN kapat' : 'Wake-on-LAN etkinleştir'}
        </button>
        <button className="secondary-button" onClick={loadWolSetting} disabled={wolLoading || wolSaving}>Durumu yenile</button>
      </div>
      <p className="settings-footnote">Tercih Windows sunucusunun yerel veritabanında saklanır ve uygulama yeniden başlatıldığında korunur. Varsayılan durum kapalıdır.</p>
    </section>
  </div>
) : activePage === 'imaging' ? (
  <ImagingPage
    apiUrl={API_URL}
    adminToken={activeAdminToken}
    apiOnline={apiOnline}
  />
) : activePage === 'network' ? (
            <div className="table-card" style={{ padding: '24px' }}>
              <div className="section-heading">
                <div>
                  <h2>Yerel Ağ Taraması</h2>
                  <span>Bu bilgisayarın bağlı olduğu yerel ağları tarayın.</span>
                </div>
              </div>

              <button
                className="primary-button"
                onClick={loadLocalNetworks}
                disabled={!apiOnline || scanning}
              >
                <Wifi size={18} />
                Yerel Ağları Bul
              </button>

              {localNetworks.length > 0 && (
                <div style={{ marginTop: '20px' }}>
                  <label>
                    Taranacak ağ
                    <select
                      value={selectedNetwork}
                      onChange={(event) => setSelectedNetwork(event.target.value)}
                      style={{ display: 'block', width: '100%', padding: '12px', marginTop: '8px' }}
                    >
                      {localNetworks.map((network) => (
                        <option key={`${network.interface}-${network.network}`} value={network.network}>
                          {network.interface} — {network.ip_address} — {network.network}
                        </option>
                      ))}
                    </select>
                  </label>

                  <button
                    className="primary-button"
                    style={{ marginTop: '16px' }}
                    onClick={scanLocalNetwork}
                    disabled={!apiOnline || scanning || !selectedNetwork}
                  >
                    <Search size={18} />
                    {scanning ? 'Ağ Taranıyor...' : 'Taramayı Başlat'}
                  </button>
                </div>
              )}

              {scanning && <p>Bağlı cihazlar aranıyor, lütfen bekleyin...</p>}

              {scanResults.length > 0 && (
                <>
                  <div className="section-heading" style={{ marginTop: '28px' }}>
                    <h2>Bulunan Cihazlar ({scanResults.length})</h2>
                  </div>
                  

                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>IP ADRESİ</th>
                          <th>MAC ADRESİ</th>
                          <th>DURUM</th>
                          <th>KAYIT</th>
                        </tr>
                      </thead>
                      <tbody>
                        {scanResults.map((device) => {
                          const registered = boards.some(
                            (board) =>
                              device.mac_address &&
                              board.mac_address.toLowerCase() === device.mac_address.toLowerCase()
                          );

                          return (
                            <tr key={device.ip_address}>
                              <td>{device.ip_address}</td>
                              <td>{device.mac_address || 'Bulunamadı'}</td>
                              <td>{device.responds_to_ping ? 'Yanıt veriyor' : 'Yanıt yok'}</td>
                              <td>
  {registered ? (
    'Kayıtlı tahta'
  ) : device.mac_address ? (
    <button
      className="secondary-button"
      onClick={() => {
  openNewForm(device);
  setActivePage('boards');
}}
    >
      Tahtaya Kaydet
    </button>
  ) : (
    'MAC bulunamadı'
  )}
</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </>
              )}

              {scanResults.length === 0 && !scanning && (
                <p style={{ marginTop: '20px' }}>
                  Henüz tarama sonucu yok. Önce yerel ağları bulun, ardından taramayı başlatın.
                </p>
              )}
            </div>
          ) : (
            <>
          <div className="welcome-banner">
            <div>
              <span className="eyebrow">MERKEZİ YÖNETİM</span>
              <h2>Okulunuzdaki tahtalar tek merkezde.</h2>
              <p>
                Kayıtlı cihazları görüntüleyin, bilgilerini düzenleyin
                ve tahta adlarını yedekleyin.
              </p>
            </div>
            <Monitor size={76} strokeWidth={1.2} />
          </div>

          {error && (
            <div className="message-box error-message">
              {error}
              <button onClick={() => setError('')} aria-label="Hatayı kapat">
                <X size={17} />
              </button>
            </div>
          )}

          {success && (
            <div className="message-box success-message">
              {success}
              <button onClick={() => setSuccess('')} aria-label="Mesajı kapat">
                <X size={17} />
              </button>
            </div>
          )}

          <div className="section-heading">
            <h2>Sistem Durumu</h2>
            <span>Canlı veritabanı bilgileri</span>
          </div>

          <div className="stats-grid">
            <div className="stat-card">
              <div className="stat-icon blue">
                <Monitor size={22} />
              </div>
              <span>Kayıtlı Tahta</span>
              <strong>{boards.length}</strong>
              <small>Veritabanındaki toplam cihaz</small>
            </div>

            <div className="stat-card">
              <div className="stat-icon green">
                <Wifi size={22} />
              </div>
              <span>Çevrim İçi</span>
              <strong>{onlineCount}</strong>
              <small>Bağlantısı aktif cihazlar</small>
            </div>

            <div className="stat-card">
              <div className="stat-icon orange">
                <HardDrive size={22} />
              </div>
              <span>İmaj İşlemleri</span>
              <strong>0</strong>
              <small>İmaj yönetimi henüz etkin değil</small>
            </div>

            <div className="stat-card">
              <div className="stat-icon purple">
                <ShieldCheck size={22} />
              </div>
              <span>API Durumu</span>
              <strong>{apiOnline ? 'Aktif' : 'Kapalı'}</strong>
              <small>{apiOnline ? 'Sunucuya erişilebiliyor' : 'Bağlantı bekleniyor'}</small>
            </div>
          </div>
          {activePage === 'overview' && (
  <AgentHealthPanel boards={boards} />
)}

          <div className="section-heading board-heading">
            <div>
              <h2>Akıllı Tahtalar</h2>
              <span>Kayıtlı cihazların yönetimi</span>
            </div>

            <button className="primary-button" onClick={() => openNewForm()}>
              <Plus size={18} />
              Tahta Ekle
            </button>
          </div>

          <div className="table-card">
            <div className="group-filters">
              <label>Kat <select value={floorFilter} onChange={e => {setFloorFilter(e.target.value); setSelectedBoardIds([]);}}><option value="">Tümü</option>{Array.from(new Set(boards.map(b => b.floor).filter((v): v is string => !!v))).sort().map(v => <option key={v}>{v}</option>)}</select></label>
              <label>Sınıf <select value={classFilter} onChange={e => {setClassFilter(e.target.value); setSelectedBoardIds([]);}}><option value="">Tümü</option>{Array.from(new Set(boards.map(b => b.classroom).filter((v): v is string => !!v))).sort().map(v => <option key={v}>{v}</option>)}</select></label>
            </div><div className="table-toolbar">
              <div className="search-box">
                <Search size={18} />
                <input
                  type="text"
                  placeholder="Tahta ara..."
                  aria-label="Tahta ara"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                />
              </div>

              <div className="toolbar-actions">
                <button
                  className="secondary-button"
                  onClick={downloadBackup}
                  disabled={!apiOnline}
                >
                  <Download size={16} />
                  Yedek İndir
                </button>

                <button
                  className="secondary-button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={!apiOnline}
                >
                  <Upload size={16} />
                  Yedek Yükle
                </button>

                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".json,application/json"
                  hidden
                  onChange={restoreBackup}
                />

                <button
                  className="secondary-button"
                  onClick={loadBoards}
                  disabled={loading}
                >
                  <RefreshCw size={16} />
                  Yenile
                </button>
              </div>
            </div>
            {selectedBoardIds.length > 0 && (
  <div
    style={{
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      flexWrap: 'wrap',
      gap: '12px',
      padding: '14px 18px',
      marginBottom: '12px',
      background: '#eff6ff',
      border: '1px solid #bfdbfe',
      borderRadius: '8px',
    }}
  >
    <strong>{selectedBoardIds.length} tahta seçildi</strong>

    <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
      <button
        className="secondary-button"
        onClick={() => setSelectedBoardIds([])}
      >
        Seçimi Temizle
      </button>

      <button
  className="secondary-button"
  onClick={() => setShowBulkRestartInfo(true)}
>
  Toplu Yeniden Başlat
</button>
    </div>
  </div>
)}

            <div className="table-scroll">
              <table>
                <thead>
  <tr>
    <th>
      <input
        type="checkbox"
        ref={selectAllCheckboxRef}
        aria-label="Görüntülenen tüm tahtaları seç"
        checked={allVisibleBoardsSelected}
        onChange={toggleAllBoards}
      />
    </th>
    <th>TAHTA ADI</th>
                    <th>MAC ADRESİ</th>
                    <th>IP ADRESİ</th>
                    <th>İŞLETİM SİSTEMİ</th>
                    <th>DURUM</th>
                    <th>İŞLEM</th>
                  </tr>
                </thead>

                <tbody>
                  {loading ? (
                    <tr>
                      <td colSpan={7} className="empty-state">
                        Tahtalar yükleniyor...
                      </td>
                    </tr>
                  ) : filteredBoards.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="empty-state">
                        {search
                          ? 'Aramanızla eşleşen tahta bulunamadı.'
                          : 'Henüz kayıtlı tahta yok. Tahta Ekle ile başlayabilirsiniz.'}
                      </td>
                    </tr>
                  ) : (
                    filteredBoards.map((board) => (
  <tr key={board.id}>
    <td>
      <input
        type="checkbox"
        aria-label={`${board.board_name} adlı tahtayı seç`}
        checked={selectedBoardIds.includes(board.id)}
        onChange={() => toggleBoardSelection(board.id)}
      />
    </td>
    <td><strong>{board.board_name}</strong></td>
                        <td>{board.mac_address}</td>
                        <td>{board.ip_address || '—'}</td>
                        <td>
  {board.telemetry?.os_release || board.operating_system || 'Belirtilmedi'}
  {board.telemetry && (
    <small style={{display: 'block'}}>
      {board.telemetry.device_type === 'etap_smartboard'
        ? 'ETAP akıllı tahta · Yüksek güven'
        : board.telemetry.device_type === 'pardus_unclassified'
          ? 'Pardus · Cihaz türü doğrulanamadı'
          : board.telemetry.device_type === 'unsupported'
            ? 'Desteklenmeyen işletim sistemi'
            : 'Cihaz türü bilgisi bekleniyor'}
    </small>
  )}
  {board.telemetry && (
    <small style={{display: 'block'}}>
      {board.telemetry.hardware_vendor || 'Üretici bilinmiyor'}
      {board.telemetry.hardware_model ? ' · ' + board.telemetry.hardware_model : ''}
      {' · '}CPU %{board.telemetry.cpu_percent} · RAM %{board.telemetry.ram_percent}
    </small>
  )}
</td>
                        <td>
  <span
    className={`status ${
      board.status === 'online' ? 'online' : 'offline'
    }`}
  >
    {board.status === 'online' ? 'Çevrim içi' : 'Çevrim dışı'}
  </span>

  <small style={{ display: 'block', marginTop: 5 }}>
    {!board.agent_configured
      ? 'Ajan anahtarı oluşturulmadı'
      : board.last_seen
        ? `Son bağlantı: ${new Date(board.last_seen).toLocaleString('tr-TR')}`
        : 'Anahtar oluşturuldu · İlk bağlantı bekleniyor'}
  </small>
</td>
                        <td>
  <button
    className="row-button"
    onClick={() => setAgentBoard(board)}
    aria-label={`${board.board_name} ajan kurulumu`}
    title="Ajan anahtarı ve kurulum"
  >
    <KeyRound size={17} />
  </button>

  <button
    className="row-button"
    onClick={() => openEditForm(board)}
    aria-label={`${board.board_name} bilgilerini düzenle`}
    title="Düzenle"
  >
    <Pencil size={17} />
  </button>
</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            <div className="table-note">
              <ShieldCheck size={16} />
              <span>
                Cihazların bağlantı durumu ajanlardan gelen son bağlantı bildirimine
göre güncellenir. Durum bilgileri otomatik olarak yenilenir.
              </span>
            </div>
          </div>
{showBulkRestartInfo && (
  <div className="modal-backdrop">
    <div className="device-modal">
      <div className="modal-heading">
        <div>
          <h2>Toplu Yeniden Başlatma</h2>
          <p>{selectedBoardIds.length} tahta seçildi.</p>
        </div>
        <button
          className="icon-button"
          onClick={() => setShowBulkRestartInfo(false)}
          aria-label="Pencereyi kapat"
        >
          <X size={19} />
        </button>
      </div>

      <p>
        Bu özellik henüz tahtalara komut göndermiyor.
        Tahta ajanı ve güvenli bağlantı tamamlandığında
        etkinleştirilecektir.
      </p>

      <div className="modal-actions">
        <button
          type="button"
          className="secondary-button"
          onClick={() => setShowBulkRestartInfo(false)}
        >
          Kapat
        </button>
      </div>
    </div>
  </div>
)}
           {agentBoard && (
  <AgentEnrollmentModal
    board={agentBoard}
    adminToken={activeAdminToken}
    apiUrl={API_URL}
    onClose={() => {
  setAgentBoard(null);
  loadBoards();
}}
  />
)}
          {showForm && (
            <div className="modal-backdrop">
              <div className="device-modal">
                <div className="modal-heading">
                  <div>
                    <h2>{editingBoard ? 'Tahta Bilgilerini Düzenle' : 'Yeni Tahta Ekle'}</h2>
                    <p>Cihaz bilgilerini girin.</p>
                  </div>
                  <button
                    className="icon-button"
                    onClick={() => setShowForm(false)}
                    aria-label="Pencereyi kapat"
                  >
                    <X size={19} />
                  </button>
                </div>

                <form onSubmit={saveBoard}>
                  {!editingBoard && (
                    <label>
                      MAC adresi
                      <input
                        required
                        value={form.mac_address}
                        placeholder="AA:BB:CC:DD:EE:FF"
                        maxLength={17}
                        onChange={(event) =>
                          setForm({ ...form, mac_address: event.target.value })
                        }
                      />
                    </label>
                  )}

                  {editingBoard && (
                    <div className="readonly-mac">
                      MAC adresi (sabit kimlik)
                      <strong>{editingBoard.mac_address}</strong>
                    </div>
                  )}

                  <label>
                    Tahta adı
                    <input
                      required
                      maxLength={100}
                      value={form.board_name}
                      placeholder="Örn. 5-A Sınıfı"
                      onChange={(event) =>
                        setForm({ ...form, board_name: event.target.value })
                      }
                    />
                  </label>

                  <label>Kat<input maxLength={50} value={form.floor} onChange={e => setForm({...form, floor: e.target.value})} /></label>
                  <label>Sınıf<input maxLength={80} value={form.classroom} onChange={e => setForm({...form, classroom: e.target.value})} /></label>
                  <label>
                    IP adresi
                    <input
                      value={form.ip_address}
                      placeholder="Örn. 192.168.1.101"
                      onChange={(event) =>
                        setForm({ ...form, ip_address: event.target.value })
                      }
                    />
                  </label>

                  <label>
                    İşletim sistemi
                    <select
                      value={form.operating_system}
                      onChange={(event) =>
                        setForm({ ...form, operating_system: event.target.value })
                      }
                    >
                      <option value="">Belirtilmedi</option>
                      <option value="Windows">Windows</option>
                      <option value="Pardus">Pardus</option>
                      <option value="Linux">Linux</option>
                      <option value="Android">Android</option>
                    </select>
                  </label>

                  <label>
                    Ajan sürümü
                    <input
                      value={form.agent_version}
                      placeholder="Örn. 1.0.0"
                      onChange={(event) =>
                        setForm({ ...form, agent_version: event.target.value })
                      }
                    />
                  </label>

                  <div className="modal-actions">
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={() => setShowForm(false)}
                    >
                      Vazgeç
                    </button>
                    <button
                      type="submit"
                      className="primary-button"
                      disabled={saving}
                    >
                      {saving ? 'Kaydediliyor...' : 'Kaydet'}
                    </button>
                  </div>
                </form>
              </div>
            </div>
          )}
            </>
          )}
        </section>
      </main>
    </div>
  );
}

export default App;
