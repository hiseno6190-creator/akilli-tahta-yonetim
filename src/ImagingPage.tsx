import { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FileArchive,
  RefreshCw,
  UploadCloud,
} from 'lucide-react';

type EnvironmentStatus = {
  configured: boolean;
  ready_for_pxe_boot: boolean;
  missing_files: string[];
  required_files: string[];
  optional_files: Record<string, boolean>;
  note: string;
  imaging_engine: string;
  imaging_engine_managed_by_this_app: boolean;
};

type Props = {
  apiUrl: string;
  adminToken: string;
  apiOnline: boolean;
};

export default function ImagingPage({ apiUrl, adminToken, apiOnline }: Props) {
  const [status, setStatus] = useState<EnvironmentStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  async function loadStatus() {
    if (!apiOnline) return;
    setLoading(true);
    setError('');
    try {
      const response = await fetch(`${apiUrl}/atimage/environment`, {
        headers: { Authorization: `Bearer ${adminToken}` },
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || 'ATimage ortamı okunamadı.');
      setStatus(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'ATimage ortamı okunamadı.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadStatus();
  }, [apiOnline]);

  async function uploadArchive(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.zip')) {
      setError('ATimage dosyalarını içeren ZIP arşivini seçin.');
      event.target.value = '';
      return;
    }

    setUploading(true);
    setError('');
    setMessage('');
    const body = new FormData();
    body.append('file', file);

    try {
      const response = await fetch(`${apiUrl}/atimage/environment`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${adminToken}` },
        body,
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || 'ATimage ortamı yüklenemedi.');
      setStatus(data.environment);
      setMessage(data.message || 'ATimage dosyaları kaydedildi.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'ATimage ortamı yüklenemedi.');
    } finally {
      setUploading(false);
      event.target.value = '';
    }
  }

  return (
    <>
      <div className="welcome-banner">
        <div>
          <span className="eyebrow">ATIMAGE PXE AÇILIŞ ORTAMI</span>
          <h2>ATimage dosyalarını PXE hazırlığı için yönetin.</h2>
          <p>Bu uygulama tahtayı ATimage ortamından başlatmaya hazırlanır. Disk imajını kopyalama ve işlem takibi ATimage tarafından yapılır.</p>
        </div>
        <FileArchive size={66} strokeWidth={1.2} />
      </div>

      {error && <div className="message-box error-message">{error}</div>}
      {message && <div className="message-box success-message">{message}</div>}

      <div className="table-card" style={{ padding: 22, marginTop: 22 }}>
        <div className="section-heading" style={{ marginTop: 0 }}>
          <div>
            <h2>ATimage açılış dosyaları</h2>
            <span>ISO'nun tamamı yerine içindeki boot, EFI ve live klasörlerini ZIP olarak yükleyin.</span>
          </div>
        </div>

        <input
          ref={inputRef}
          type="file"
          accept=".zip"
          hidden
          disabled={uploading}
          onChange={uploadArchive}
        />

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button
            className="primary-button"
            disabled={!apiOnline || uploading}
            onClick={() => inputRef.current?.click()}
          >
            <UploadCloud size={17} />
            {uploading ? 'Arşiv işleniyor...' : 'ATimage ZIP dosyasını yükle'}
          </button>
          <button className="secondary-button" disabled={loading} onClick={loadStatus}>
            <RefreshCw size={16} /> Durumu yenile
          </button>
        </div>
      </div>

      <div className="section-heading">
        <div>
          <h2>Ortam doğrulaması</h2>
          <span>Gerekli ATimage açılış dosyalarının sunucuda bulunma durumu.</span>
        </div>
      </div>

      <div className="table-card" style={{ padding: 20 }}>
        {!status ? (
          <p>{loading ? 'Ortam denetleniyor...' : 'Henüz ortam bilgisi alınamadı.'}</p>
        ) : (
          <>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
              {status.configured ? <CheckCircle2 color="#16a34a" /> : <AlertTriangle color="#d97706" />}
              <strong>{status.configured ? 'Gerekli ATimage dosyaları bulundu' : 'ATimage ortamı eksik veya yüklenmedi'}</strong>
            </div>
            <div className="table-scroll">
              <table>
                <thead><tr><th>GEREKLİ DOSYA</th><th>DURUM</th></tr></thead>
                <tbody>
                  {status.required_files.map((name) => {
                    const missing = status.missing_files.includes(name);
                    return (
                      <tr key={name}>
                        <td><code>{name}</code></td>
                        <td><span className={`status ${missing ? 'offline' : 'online'}`}>{missing ? 'Eksik' : 'Bulundu'}</span></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="table-note" style={{ marginTop: 16 }}>
              <AlertTriangle size={17} />
              <span>{status.note}</span>
            </div>
          </>
        )}
      </div>

      <div className="table-card" style={{ padding: 20, marginTop: 20 }}>
        <h2 style={{ marginTop: 0 }}>Görev ayrımı</h2>
        <ul>
          <li>Bu uygulama: ATimage açılış ortamını hazırlar ve PXE ile başlatma altyapısını sağlar.</li>
          <li>ATimage: tahtada kendi ekranını açar; imajı kendi sunucusundan kopyalar ve ilerlemeyi kendi ekranında gösterir.</li>
          <li>Bu uygulama imaj kopyalama motoru değildir; ATimage işleminin ilerleme yüzdesini üretmez.</li>
        </ul>
        <p className="table-note">
          PXE servisleri ve BIOS/UEFI açılış zinciri henüz etkinleştirilmedi. Dosyaların doğrulanması tek başına tahtanın PXE ile açılabildiği anlamına gelmez.
        </p>
      </div>
    </>
  );
}
