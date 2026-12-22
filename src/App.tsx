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
  ChevronRight
} from 'lucide-react';

const boards = [
  {
    name: 'Akıllı Tahta 01',
    mac: '00:00:00:00:00:01',
    ip: '192.168.1.101',
    system: 'Pardus',
    status: 'Bağlı'
  },
  {
    name: 'Akıllı Tahta 02',
    mac: '00:00:00:00:00:02',
    ip: '192.168.1.102',
    system: 'Windows',
    status: 'Bağlı'
  },
  {
    name: 'Akıllı Tahta 03',
    mac: '00:00:00:00:00:03',
    ip: '192.168.1.103',
    system: 'Pardus',
    status: 'Çevrim dışı'
  }
];

function App() {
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
          <a className="menu-item active">
            <LayoutDashboard size={19} />
            <span>Genel Bakış</span>
          </a>
          <a className="menu-item">
            <Monitor size={19} />
            <span>Akıllı Tahtalar</span>
          </a>
          <a className="menu-item">
            <HardDrive size={19} />
            <span>İmaj Yönetimi</span>
          </a>
          <a className="menu-item">
            <Wifi size={19} />
            <span>Ağ Durumu</span>
          </a>
          <a className="menu-item">
            <ShieldCheck size={19} />
            <span>Güvenlik</span>
          </a>
        </nav>

        <div className="sidebar-bottom">
          <a className="menu-item">
            <Settings size={19} />
            <span>Ayarlar</span>
          </a>
          <div className="version">Sürüm 1.0.0</div>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div>
            <h1>Genel Bakış</h1>
            <p>Akıllı tahta yönetim merkezine hoş geldiniz.</p>
          </div>

          <div className="topbar-actions">
            <button className="icon-button" aria-label="Bildirimler">
              <Bell size={20} />
            </button>
            <div className="admin-profile">
              <div className="avatar">Y</div>
              <div>
                <strong>Yönetici</strong>
                <span>Sistem yöneticisi</span>
              </div>
            </div>
          </div>
        </header>

        <section className="dashboard-content">
          <div className="welcome-banner">
            <div>
              <span className="eyebrow">MERKEZİ YÖNETİM</span>
              <h2>Okulunuzdaki tahtalar tek merkezde.</h2>
              <p>
                Cihazları takip edin, sistem durumlarını kontrol edin
                ve imaj işlemlerini yönetin.
              </p>
            </div>
            <Monitor size={76} strokeWidth={1.2} />
          </div>

          <div className="section-heading">
            <h2>Sistem Durumu</h2>
            <span>Özet bilgiler</span>
          </div>

          <div className="stats-grid">
            <div className="stat-card">
              <div className="stat-icon blue">
                <Monitor size={22} />
              </div>
              <span>Kayıtlı Tahta</span>
              <strong>0</strong>
              <small>Henüz cihaz kaydedilmedi</small>
            </div>

            <div className="stat-card">
              <div className="stat-icon green">
                <Wifi size={22} />
              </div>
              <span>Çevrim İçi</span>
              <strong>0</strong>
              <small>Bağlı cihaz bulunmuyor</small>
            </div>

            <div className="stat-card">
              <div className="stat-icon orange">
                <HardDrive size={22} />
              </div>
              <span>İmaj İşlemleri</span>
              <strong>0</strong>
              <small>Henüz işlem başlatılmadı</small>
            </div>

            <div className="stat-card">
              <div className="stat-icon purple">
                <ShieldCheck size={22} />
              </div>
              <span>Ajan Durumu</span>
              <strong>Hazır</strong>
              <small>Ajan altyapısı hazırlanacak</small>
            </div>
          </div>

          <div className="section-heading board-heading">
            <div>
              <h2>Akıllı Tahtalar</h2>
              <span>Kayıtlı cihazların yönetimi</span>
            </div>

            <button className="primary-button">
              <Plus size={18} />
              Tahta Ekle
            </button>
          </div>

          <div className="table-card">
            <div className="table-toolbar">
              <div className="search-box">
                <Search size={18} />
                <input
                  type="text"
                  placeholder="Tahta ara..."
                  aria-label="Tahta ara"
                />
              </div>
              <button className="secondary-button">
                <RefreshCw size={16} />
                Yenile
              </button>
            </div>

            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>TAHTA ADI</th>
                    <th>MAC ADRESİ</th>
                    <th>IP ADRESİ</th>
                    <th>İŞLETİM SİSTEMİ</th>
                    <th>DURUM</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {boards.map((board) => (
                    <tr key={board.mac}>
                      <td><strong>{board.name}</strong></td>
                      <td>{board.mac}</td>
                      <td>{board.ip}</td>
                      <td>{board.system}</td>
                      <td>
                        <span
                          className={
                            board.status === 'Bağlı'
                              ? 'status online'
                              : 'status offline'
                          }
                        >
                          {board.status}
                        </span>
                      </td>
                      <td>
                        <button
                          className="row-button"
                          aria-label={`${board.name} ayrıntıları`}
                        >
                          <ChevronRight size={18} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="table-note">
              <ShieldCheck size={16} />
              <span>
                Bu listedeki cihazlar örnek veridir. Gerçek cihazlar
                ajan bağlantısı kurulduğunda listelenecektir.
              </span>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}

export default App;
