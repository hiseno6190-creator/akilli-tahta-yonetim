
import { useEffect, useRef, useState } from 'react';
import { Download, FileUp, HardDrive, RefreshCw, ShieldCheck, Trash2, X } from 'lucide-react';

type ISOImage = {
  id: string;
  filename: string;
  size_bytes: number;
  size_gib: number;
  sha256: string;
  created_at: string;
};

type Props = {
  apiUrl: string;
  adminToken: string;
  apiOnline: boolean;
};

export default function ImagingPage({ apiUrl, adminToken, apiOnline }: Props) {
  const [images, setImages] = useState<ISOImage[]>([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const fileInput = useRef<HTMLInputElement>(null);

  async function loadImages() {
    setLoading(true);
    setError('');
    try {
      const response = await fetch(`${apiUrl}/imaging/isos`, {
        headers: { Authorization: `Bearer ${adminToken}` },
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'ISO listesi alınamadı.');
      setImages(Array.isArray(data) ? data : []);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'ISO listesi alınamadı.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (apiOnline) void loadImages();
  }, [apiOnline]);

  async function uploadImage(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;

    if (!file.name.toLowerCase().endsWith('.iso')) {
      setError('Yalnızca ISO dosyası yükleyebilirsiniz.');
      event.target.value = '';
      return;
    }

    setUploading(true);
    setProgress(0);
    setError('');
    setSuccess('');

    const body = new FormData();
    body.append('file', file);

    try {
      await new Promise<void>((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open('POST', `${apiUrl}/imaging/isos`);
        xhr.setRequestHeader('Authorization', `Bearer ${adminToken}`);

        xhr.upload.onprogress = (e) => {
          if (e.lengthComputable) {
            setProgress(Math.round(e.loaded / e.total * 100));
          }
        };

        xhr.onload = () => {
          let data: any = {};
          try { data = JSON.parse(xhr.responseText || '{}'); } catch {}
          if (xhr.status >= 200 && xhr.status < 300) {
            resolve();
          } else {
            reject(new Error(data.detail || `Yükleme başarısız: ${xhr.status}`));
          }
        };

        xhr.onerror = () => reject(new Error('Ağ bağlantısı kesildi.'));
        xhr.onabort = () => reject(new Error('Yükleme iptal edildi.'));
        xhr.send(body);
      });

      setSuccess(`${file.name} başarıyla yüklendi.`);
      await loadImages();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'ISO yüklenemedi.');
    } finally {
      setUploading(false);
      setProgress(0);
      event.target.value = '';
    }
  }

  async function downloadImage(image: ISOImage) {
    setError('');
    try {
      const response = await fetch(
        `${apiUrl}/imaging/isos/${image.id}/file`,
        { headers: { Authorization: `Bearer ${adminToken}` } }
      );

      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.detail || 'ISO indirilemedi.');
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = image.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'ISO indirilemedi.');
    }
  }

  async function deleteImage(image: ISOImage) {
    if (!window.confirm(`${image.filename} kalıcı olarak silinsin mi?`)) return;

    setError('');
    try {
      const response = await fetch(
        `${apiUrl}/imaging/isos/${image.id}`,
        {
          method: 'DELETE',
          headers: { Authorization: `Bearer ${adminToken}` },
        }
      );

      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || 'ISO silinemedi.');

      setImages(current => current.filter(item => item.id !== image.id));
      setSuccess(`${image.filename} silindi.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'ISO silinemedi.');
    }
  }

  function fileSize(bytes: number) {
    if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
    if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
    return `${(bytes / 1024).toFixed(1)} KB`;
  }

  return (
    <>
      <div className="welcome-banner">
        <div>
          <span className="eyebrow">ATIMAGE ISO DEPOSU</span>
          <h2>İmaj dosyalarını yönetin.</h2>
          <p>ATimage ile hazırladığınız ISO dosyasını Windows sunucusuna yükleyin.</p>
        </div>
        <HardDrive size={70} strokeWidth={1.2} />
      </div>

      {error && (
        <div className="message-box error-message">
          {error}
          <button onClick={() => setError('')}><X size={17} /></button>
        </div>
      )}

      {success && (
        <div className="message-box success-message">
          {success}
          <button onClick={() => setSuccess('')}><X size={17} /></button>
        </div>
      )}

      <div className="table-card" style={{ padding: 22, marginTop: 22 }}>
        <div className="section-heading" style={{ marginTop: 0 }}>
          <div>
            <h2>ISO dosyası yükle</h2>
            <span>ISO dosyası için sunucu sınırı 20 GiB'dir.</span>
          </div>
        </div>

        <input
          ref={fileInput}
          type="file"
          accept=".iso"
          hidden
          disabled={uploading}
          onChange={uploadImage}
        />

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button
            className="primary-button"
            disabled={!apiOnline || uploading}
            onClick={() => fileInput.current?.click()}
          >
            <FileUp size={17} />
            {uploading ? 'Yükleniyor...' : 'ISO seç ve yükle'}
          </button>

          <button
            className="secondary-button"
            disabled={loading || uploading}
            onClick={loadImages}
          >
            <RefreshCw size={16} /> Yenile
          </button>
        </div>

        {uploading && (
          <div style={{ marginTop: 20 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 7 }}>
              <strong>Yükleme ilerlemesi</strong>
              <strong>{progress}%</strong>
            </div>
            <div style={{ height: 10, background: '#e2e8f0', borderRadius: 8, overflow: 'hidden' }}>
              <div style={{ width: `${progress}%`, height: '100%', background: '#2563eb' }} />
            </div>
            <small>Yükleme bitene kadar uygulamayı kapatmayın.</small>
          </div>
        )}
      </div>

      <div className="section-heading">
        <div>
          <h2>Sunucudaki ISO dosyaları</h2>
          <span>{images.length} dosya kayıtlı</span>
        </div>
      </div>

      <div className="table-card">
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>DOSYA ADI</th>
                <th>BOYUT</th>
                <th>YÜKLENME TARİHİ</th>
                <th>SHA-256</th>
                <th>İŞLEMLER</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={5} className="empty-state">ISO listesi yükleniyor...</td></tr>
              ) : images.length === 0 ? (
                <tr><td colSpan={5} className="empty-state">Henüz ISO yüklenmedi.</td></tr>
              ) : images.map(image => (
                <tr key={image.id}>
                  <td>
                    <strong>{image.filename}</strong>
                    <small style={{ display: 'block', marginTop: 5 }}>{image.id}</small>
                  </td>
                  <td>{fileSize(image.size_bytes)}</td>
                  <td>{new Date(image.created_at).toLocaleString('tr-TR')}</td>
                  <td>
                    <code title={image.sha256}>{image.sha256.slice(0, 16)}…</code>
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: 7 }}>
                      <button
                        className="row-button"
                        title="ISO indir"
                        onClick={() => downloadImage(image)}
                      >
                        <Download size={17} />
                      </button>
                      <button
                        className="row-button"
                        title="ISO sil"
                        onClick={() => deleteImage(image)}
                      >
                        <Trash2 size={17} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="table-note">
          <ShieldCheck size={16} />
          <span>Bu ekran ISO dosyalarını saklar ve yönetir. PXE ile tahtalara imaj dağıtımı henüz etkin değildir.</span>
        </div>
      </div>
    </>
  );
}
