
import { useState } from 'react';
import { Copy, KeyRound, ShieldCheck, X } from 'lucide-react';

type AgentEnrollmentModalProps = {
  board: {
    id: number;
    board_name: string;
    mac_address: string;
    agent_configured: boolean;
    last_seen: string | null;
  };
  adminToken: string;
  apiUrl: string;
  onClose: () => void;
};

type EnrollmentResponse = {
  device_id: number;
  board_name: string;
  enrollment_code: string;
  expires_in_minutes: number;
  message: string;
};

export default function AgentEnrollmentModal({
  board,
  adminToken,
  apiUrl,
  onClose,
}: AgentEnrollmentModalProps) {
  const [code, setCode] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [caDownloading, setCaDownloading] = useState(false);

  async function generateCode() {
    const warning = board.agent_configured
      ? 'Mevcut ajan anahtarı geçersiz olacak. Yeni kayıt tamamlanana kadar bağlantı kesilebilir. Devam edilsin mi?'
      : 'Bu tahta için tek kullanımlık kayıt kodu üretilecek. Devam edilsin mi?';

    if (!window.confirm(warning)) return;

    setLoading(true);
    setError('');
    setCode('');
    setCopied(false);

    try {
      const response = await fetch(
        `${apiUrl}/devices/${board.id}/enrollment-code`,
        {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${adminToken}`,
          },
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || `İstek başarısız: ${response.status}`);
      }

      const result = data as EnrollmentResponse;

      if (!result.enrollment_code) {
        throw new Error('Sunucu kayıt kodu üretmedi.');
      }

      setCode(result.enrollment_code);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Kayıt kodu oluşturulamadı.'
      );
    } finally {
      setLoading(false);
    }
  }

  async function downloadCaCertificate() {
    setCaDownloading(true);
    setError('');

    try {
      const response = await fetch(apiUrl + '/security/ca-certificate', {
        headers: {
          Authorization: 'Bearer ' + adminToken,
        },
      });

      if (!response.ok) {
        let message = 'Okul sertifikası indirilemedi.';
        try {
          const data = await response.json();
          message = data.detail || message;
        } catch {
          // Sunucudan JSON hata açıklaması gelmediyse genel mesajı koru.
        }
        throw new Error(message);
      }

      const blob = await response.blob();
      const downloadUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = downloadUrl;
      link.download = 'ca.crt';
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(downloadUrl);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Okul sertifikası indirilemedi.'
      );
    } finally {
      setCaDownloading(false);
    }
  }

  async function copyCode() {
    if (!code) return;

    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
    } catch {
      setError('Otomatik kopyalama başarısız. Kodu elle kopyalayın.');
    }
  }

  return (
    <div className="modal-backdrop">
      <div className="device-modal">
        <div className="modal-heading">
          <div>
            <h2>
              <KeyRound
                size={20}
                style={{ verticalAlign: 'middle', marginRight: 8 }}
              />
              Güvenli Ajan Kaydı
            </h2>
            <p>{board.board_name}</p>
          </div>

          <button
            className="icon-button"
            onClick={onClose}
            aria-label="Pencereyi kapat"
          >
            <X size={19} />
          </button>
        </div>

        <div className="readonly-mac">
          Tahtanın fiziksel MAC adresi
          <strong>{board.mac_address}</strong>
        </div>

        <div style={{ marginTop: 16, marginBottom: 16 }}>
          <button
            type="button"
            className="secondary-button"
            onClick={downloadCaCertificate}
            disabled={caDownloading}
          >
            <ShieldCheck size={16} />
            {caDownloading ? 'Sertifika indiriliyor...' : 'Okul CA Sertifikasını İndir'}
          </button>
          <p style={{ marginTop: 8 }}>
            İndirilen ca.crt dosyasını Pardus ana imajı hazırlanırken proje
            klasöründeki certs/ klasörüne koyun. Tahtalara kurulum sırasında
            otomatik aktarılır. Özel anahtarlar hiçbir zaman tahtaya kopyalanmaz.
          </p>
        </div>

        <div
          style={{
            padding: 14,
            borderRadius: 8,
            background: '#eff6ff',
            border: '1px solid #bfdbfe',
            marginTop: 16,
            marginBottom: 18,
          }}
        >
          <strong style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <ShieldCheck size={18} />
            Tek kullanımlık güvenli kayıt
          </strong>
          <p style={{ marginBottom: 0 }}>
            Bu kod yalnızca bu tahtanın MAC adresiyle kullanılabilir.
            Sunucu kodu doğruladıktan sonra tahtaya özel kalıcı ajan
            anahtarı üretir. Kod 30 dakika geçerlidir ve bir kez kullanılır.
          </p>
        </div>

        {!code && (
          <>
            <p>
              Kurulumdan önce bu tahta için kayıt kodu üretin.
              Daha önce kayıtlıysa yeni kod eski ajan anahtarını iptal eder.
            </p>

            <button
              className="primary-button"
              onClick={generateCode}
              disabled={loading}
            >
              <KeyRound size={17} />
              {loading ? 'Kod oluşturuluyor...' : 'Tek Kullanımlık Kod Üret'}
            </button>
          </>
        )}

        {code && (
          <>
            <label>
              Bu tahtaya özel kayıt kodu
              <textarea
                readOnly
                value={code}
                rows={3}
                style={{
                  width: '100%',
                  marginTop: 8,
                  resize: 'vertical',
                  fontFamily: 'monospace',
                  overflowWrap: 'anywhere',
                }}
              />
            </label>

            <button
              className="secondary-button"
              onClick={copyCode}
              style={{ marginTop: 10 }}
            >
              <Copy size={16} />
              {copied ? 'Kopyalandı' : 'Kayıt Kodunu Kopyala'}
            </button>

            <div
              style={{
                marginTop: 16,
                padding: 14,
                borderRadius: 8,
                background: '#fef3c7',
                border: '1px solid #fcd34d',
              }}
            >
              <strong>Güvenlik uyarısı</strong>
              <p style={{ marginBottom: 0 }}>
                Kodu yalnızca ilgili tahtanın ilk kurulumunda kullanın.
                Kod kullanıldıktan sonra tekrar geçerli olmayacaktır.
              </p            >
            </div>

            <h3 style={{ marginTop: 22 }}>Pardus tahtasında kurulum</h3>

            <ol style={{ paddingLeft: 22, lineHeight: 1.8 }}>
              <li>Proje dosyalarını Pardus tahtasına kopyalayın.</li>
              <li>Proje klasöründe terminal açın.</li>
              <li>Kurulumu başlatın:</li>
            </ol>

            <pre
              style={{
                whiteSpace: 'pre-wrap',
                overflowWrap: 'anywhere',
                padding: 10,
                borderRadius: 6,
                background: '#f1f5f9',
              }}
            >
              sudo bash packaging/install-pardus.sh
            </pre>

            <p>
              Kurulum sırasında sunucu adresini ve bu kayıt kodunu girin.
              Sunucu tahtaya özel ajan anahtarını otomatik oluşturacaktır.
            </p>
          </>
        )}

        {error && (
          <div className="message-box error-message" style={{ marginTop: 14 }}>
            {error}
          </div>
        )}

        <div className="modal-actions">
          <button className="secondary-button" onClick={onClose}>
            Kapat
          </button>
        </div>
      </div>
    </div>
  );
}
