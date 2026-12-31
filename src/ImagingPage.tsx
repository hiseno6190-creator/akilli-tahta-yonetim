
import { useEffect, useRef, useState } from 'react';
import {
  Download,
  FileUp,
  HardDrive,
  RefreshCw,
  ShieldCheck,
  Trash2,
  X,
  Play,
  Ban,
} from 'lucide-react';

type ISOImage = {
  id: string;
  filename: string;
  size_bytes: number;
  size_gib: number;
  sha256: string;
  created_at: string;
};

type Board = {
  id: number;
  mac_address: string;
  board_name: string;
  operating_system: string | null;
  status: string;
  agent_configured: boolean;
  device_id_configured: boolean;
  public_key_configured: boolean;
  agent_version: string | null;
  last_seen: string | null;
};

type Deployment = {
  id: string;
  image_id: string;
  image_filename: string;
  device_id: number;
  mac_address: string;
  board_name: string;
  state: string;
  progress_percent: number;
  bytes_written: number;
  total_bytes: number;
  error_message: string | null;
  created_at: string;
  authorized_at: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
};

type Props = {
  apiUrl: string;
  adminToken: string;
  apiOnline: boolean;
};

const stateLabels: Record<string, string> = {
  authorized: 'Yetkilendirildi · PXE bekleniyor',
  booting: 'PXE ile açılıyor',
  imaging: 'İmajlama sürüyor',
  verifying: 'İmaj doğrulanıyor',
  completed: 'Tamamlandı',
  failed: 'Başarısız',
  cancelled: 'İptal edildi',
};

export default function ImagingPage({
  apiUrl,
  adminToken,
  apiOnline,
}: Props) {
  const [images, setImages] = useState<ISOImage[]>([]);
  const [boards, setBoards] = useState<Board[]>([]);
  const [deployments, setDeployments] = useState<Deployment[]>([]);
  const [selectedImage, setSelectedImage] = useState('');
  const [selectedBoards, setSelectedBoards] = useState<number[]>([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [starting, setStarting] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const fileInput = useRef<HTMLInputElement>(null);

  async function request(path: string, options: RequestInit = {}) {
    const response = await fetch(`${apiUrl}${path}`, {
      ...options,
      headers: {
        Authorization: `Bearer ${adminToken}`,
        ...(options.headers || {}),
      },
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(data.detail || `İstek başarısız: ${response.status}`);
    }

    return data;
  }

  async function loadAll() {
    if (!apiOnline) return;

    setLoading(true);
    setError('');

    try {
      const [imageData, boardData, deploymentData] = await Promise.all([
        request('/imaging/isos'),
        request('/devices'),
        request('/imaging/deployments'),
      ]);

      setImages(Array.isArray(imageData) ? imageData : []);
      setBoards(Array.isArray(boardData) ? boardData : []);
      setDeployments(Array.isArray(deploymentData) ? deploymentData : []);

      if (
        !selectedImage &&
        Array.isArray(imageData) &&
        imageData.length > 0
      ) {
        setSelectedImage(imageData[0].id);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Veriler yüklenemedi.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (apiOnline) void loadAll();
  }, [apiOnline]);

  useEffect(() => {
    if (!apiOnline) return;

    const timer = window.setInterval(() => {
      void loadAll();
    }, 10000);

    return () => window.clearInterval(timer);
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
            setProgress(Math.round((e.loaded / e.total) * 100));
          }
        };

        xhr.onload = () => {
          let data: any = {};
          try {
            data = JSON.parse(xhr.responseText || '{}');
          } catch {
            // JSON olmayan yanıt.
          }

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
      await loadAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'ISO yüklenemedi.');
    } finally {
      setUploading(false);
      setProgress(0);
      event.target.value = '';
    }
  }

  async function downloadImage(image: ISOImage) {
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

    try {
      await request(`/imaging/isos/${image.id}`, { method: 'DELETE' });
      setSuccess(`${image.filename} silindi.`);
      await loadAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'ISO silinemedi.');
    }
  }

  function toggleBoard(id: number) {
    setSelectedBoards((current) =>
      current.includes(id)
        ? current.filter((item) => item !== id)
        : [...current, id]
    );
  }

  function isAgentlessInitialImaging(board: Board) {
    return (
      !board.agent_configured &&
      !board.device_id_configured &&
      !board.public_key_configured &&
      !board.last_seen &&
      !board.agent_version
    );
  }

  function isVerifiedAgent(board: Board) {
    return (
      board.agent_configured &&
      board.device_id_configured &&
      board.status === 'online' &&
      !!board.last_seen &&
      (board.operating_system || '').trim().toLowerCase() === 'pardus'
    );
  }

  function canImage(board: Board) {
    return isVerifiedAgent(board) || isAgentlessInitialImaging(board);
  }

  function eligibilityLabel(board: Board) {
    if (isAgentlessInitialImaging(board)) {
      return 'Ajan yok · İlk imaj için yönetici onayıyla uygun';
    }

    if (!board.agent_configured && board.public_key_configured) {
      return 'Eski cihaz anahtarı kaydı var · Yeniden kayıt gerekli';
    }

    if (!board.agent_configured) {
      return 'Ajan anahtarı oluşturulmamış';
    }

    if (!board.device_id_configured) {
      return 'Ajan kaydı eksik · Cihaz UUID kimliği yok';
    }

    if (board.status !== 'online' || !board.last_seen) {
      return 'Ajan çevrimdışı · Son 180 saniyede bağlantı yok';
    }

    if ((board.operating_system || '').trim().toLowerCase() !== 'pardus') {
      return `Pardus doğrulanmadı · Bildirilen: ${board.operating_system || 'bilinmiyor'}`;
    }

    return 'Çevrimiçi ajan · Pardus doğrulandı';
  }

  async function startDeployment() {
    if (!selectedImage) {
      setError('Önce bir ISO dosyası seçin.');
      return;
    }

    if (selectedBoards.length === 0) {
      setError('İmajlanacak en az bir tahta seçin.');
      return;
    }

    const selected = boards.filter((board) =>
      selectedBoards.includes(board.id)
    );

    const names = selected.map((board) => board.board_name).join(', ');

    if (
      !window.confirm(
        `DİKKAT: Seçilen tahtalardaki mevcut sistem silinerek yeniden kurulabilir.\n\n` +
        `Tahtalar: ${names}\n\n` +
        `İşlem için açık yetki verilsin mi?`
      )
    ) {
      return;
    }

    setStarting(true);
    setError('');
    setSuccess('');

    try {
      const result = await request('/imaging/deployments', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          image_id: selectedImage,
          devices: selectedBoards,
        }),
      });

      setSuccess(
        `${result.count} tahta için imajlama yetkisi oluşturuldu. ` +
        'PXE hizmeti henüz etkin olmadığı için tahtalara henüz imaj gönderilmiyor.'
      );

      setSelectedBoards([]);
      await loadAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Yetkilendirme başarısız.');
    } finally {
      setStarting(false);
    }
  }

  async function cancelDeployment(item: Deployment) {
    if (
      !window.confirm(
        `${item.board_name} için bekleyen imajlama yetkisi iptal edilsin mi?`
      )
    ) {
      return;
    }

    try {
      await request(
        `/imaging/deployments/${item.id}/cancel`,
        { method: 'POST' }
      );

      setSuccess('İmajlama yetkisi iptal edildi.');
      await loadAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'İptal işlemi başarısız.');
    }
  }

  function fileSize(bytes: number) {
    if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
    if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
    return `${(bytes / 1024).toFixed(1)} KB`;
  }

  function date(value: string | null) {
    return value ? new Date(value).toLocaleString('tr-TR') : '—';
  }

  return (
    <>
      <div className="welcome-banner">
        <div>
          <span className="eyebrow">ATIMAGE ISO DEPOSU</span>
          <h2>İmaj dosyalarını ve dağıtımı yönetin.</h2>
          <p>ISO dosyasını yükleyin, tahtaları seçin ve imajlama yetkisini verin.</p>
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
            <span>Sunucu sınırı 20 GiB'dir.</span>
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
            onClick={loadAll}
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
              {images.length === 0 ? (
                <tr><td colSpan={5} className="empty-state">Henüz ISO yüklenmedi.</td></tr>
              ) : images.map((image) => (
                <tr key={image.id}>
                  <td>
                    <strong>{image.filename}</strong>
                    <small style={{ display: 'block', marginTop: 5 }}>{image.id}</small>
                  </td>
                  <td>{fileSize(image.size_bytes)}</td>
                  <td>{date(image.created_at)}</td>
                  <td><code title={image.sha256}>{image.sha256.slice(0, 16)}…</code></td>
                  <td>
                    <div style={{ display: 'flex', gap: 7 }}>
                      <button className="row-button" title="ISO indir" onClick={() => downloadImage(image)}>
                        <Download size={17} />
                      </button>
                      <button className="row-button" title="ISO sil" onClick={() => deleteImage(image)}>
                        <Trash2 size={17} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="section-heading">
        <div>
          <h2>İmajlama yetkilendirmesi</h2>
          <span>İlk imaj için ajansız kayıtlı tahtalar; sonraki imajlar için çevrimiçi ve doğrulanmış Pardus ajanları seçilebilir.</span>
        </div>
      </div>

      <div className="table-card" style={{ padding: 20 }}>
        <label style={{ display: 'block', marginBottom: 14 }}>
          <strong>Dağıtılacak ISO</strong>
          <select
            value={selectedImage}
            onChange={(event) => setSelectedImage(event.target.value)}
            style={{ display: 'block', width: '100%', padding: 12, marginTop: 8 }}
          >
            <option value="">ISO seçin</option>
            {images.map((image) => (
              <option key={image.id} value={image.id}>
                {image.filename} · {fileSize(image.size_bytes)}
              </option>
            ))}
          </select>
        </label>

        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>SEÇ</th>
                <th>TAHTA</th>
                <th>MAC ADRESİ</th>
                <th>İŞLETİM SİSTEMİ</th>
                <th>UYGUNLUK</th>
              </tr>
            </thead>
            <tbody>
              {boards.length === 0 ? (
                <tr><td colSpan={5} className="empty-state">Kayıtlı tahta bulunamadı.</td></tr>
              ) : boards.map((board) => {
                const eligible = canImage(board);

                return (
                  <tr key={board.id}>
                    <td>
                      <input
                        type="checkbox"
                        checked={selectedBoards.includes(board.id)}
                        disabled={!eligible}
                        onChange={() => toggleBoard(board.id)}
                      />
                    </td>
                    <td><strong>{board.board_name}</strong></td>
                    <td>{board.mac_address}</td>
                    <td>{board.operating_system || 'Belirtilmedi'}</td>
                    <td>
                      {eligible ? (
                        <span className={`status ${isVerifiedAgent(board) ? 'online' : 'offline'}`}>{eligibilityLabel(board)}</span>
                      ) : (
                        <span className="status offline">{eligibilityLabel(board)}</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', marginTop: 18 }}>
          <strong>{selectedBoards.length} tahta seçildi</strong>
          <button
            className="primary-button"
            disabled={!apiOnline || starting || !selectedImage || selectedBoards.length === 0}
            onClick={startDeployment}
          >
            <Play size={16} />
            {starting ? 'Yetkilendiriliyor...' : 'İmajlama yetkisi ver'}
          </button>
        </div>

        <div className="table-note">
          <ShieldCheck size={16} />
          <span>Bu işlem mevcut işletim sisteminin silinmesine yol açabilir. Her dağıtım için yönetici onayı gerekir.</span>
        </div>
      </div>

      <div className="section-heading">
        <div>
          <h2>İmajlama işlem geçmişi</h2>
          <span>{deployments.length} işlem kayıtlı · Liste otomatik yenilenir.</span>
        </div>
      </div>

      <div className="table-card">
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>TAHTA</th>
                <th>ISO</th>
                <th>DURUM</th>
                <th>İLERLEME</th>
                <th>OLUŞTURULMA</th>
                <th>İŞLEM</th>
              </tr>
            </thead>
            <tbody>
              {deployments.length === 0 ? (
                <tr><td colSpan={6} className="empty-state">Henüz imajlama işlemi yok.</td></tr>
              ) : deployments.map((item) => (
                <tr key={item.id}>
                  <td>
                    <strong>{item.board_name}</strong>
                    <small style={{ display: 'block' }}>{item.mac_address}</small>
                  </td>
                  <td>{item.image_filename}</td>
                  <td>
                    <strong>{stateLabels[item.state] || item.state}</strong>
                    {item.error_message && (
                      <small style={{ display: 'block', color: '#dc2626' }}>{item.error_message}</small>
                    )}
                  </td>
                  <td>
                    {item.progress_percent}%
                    <div style={{ height: 7, minWidth: 90, background: '#e2e8f0', borderRadius: 6, overflow: 'hidden', marginTop: 5 }}>
                      <div style={{ width: `${item.progress_percent}%`, height: '100%', background: '#2563eb' }} />
                    </div>
                  </td>
                  <td>{date(item.created_at)}</td>
                  <td>
                    {item.state === 'authorized' ? (
                      <button
                        className="row-button"
                        title="Yetkiyi iptal et"
                        onClick={() => cancelDeployment(item)}
                      >
                        <Ban size={17} />
                      </button>
                    ) : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="table-note">
          <ShieldCheck size={16} />
          <span>PXE bağlantısı tamamlanana kadar yetkilendirilen işlemler beklemede görünür. Gerçek ilerleme, PXE istemcisi bağlandıktan sonra raporlanacaktır.</span>
        </div>
      </div>
    </>
  );
}
