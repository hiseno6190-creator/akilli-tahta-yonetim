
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

type TokenResponse = {
  device_id: number;
  board_name: string;
  agent_token: string;
  message: string;
};

export default function AgentEnrollmentModal({
  board,
  adminToken,
  apiUrl,
  onClose,
}: AgentEnrollmentModalProps) {
  const [token, setToken] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);

  async function generateToken() {
    const warning = board.agent_configured
      ? 'Bu tahtanın mevcut ajan anahtarı geçersiz olacak. ' +
        'Tahtaya yeni anahtar girilene kadar ajan bağlantısı kesilebilir. Devam edilsin mi?'
      : 'Bu tahta için yeni bir ajan anahtarı üretilecek. Devam edilsin mi?';

    if (!window.confirm(warning)) return;

    setLoading(true);
    setError('');
    setToken('');
    setCopied(false);

    try {
      const response = await fetch(
        `${apiUrl}/devices/${board.id}/agent-token`,
        {
          method: 'POST',
          headers: {
            Authorization: `Bearer ${adminToken}`,
          },
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || `İstek başarısız: ${response.status}`
        );
      }

      const result = data as TokenResponse;

      if (!result.agent_token) {
        throw new Error('Sunucu anahtar üretmedi.');
      }

      setToken(result.agent_token);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Ajan anahtarı oluşturulamadı.'
      );
    } finally {
      setLoading(false);
    }
  }

  async function copyToken() {
    if (!token) return;

    try {
      await navigator.clipboard.writeText(token);
      setCopied(true);
    } catch {
      setError(
        'Otomatik kopyalama başarısız. Anahtarı seçip elle kopyalayın.'
      );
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
              Ajan Kaydı ve Kurulumu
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

        <div style={{ marginBottom: 18 }}>
          <div className="readonly-mac">
            Tahtanın MAC adresi
            <strong>{board.mac_address}</strong>
          </div>
        </div>

        <div
          style={{
            padding: 14,
            borderRadius: 8,
            background: '#eff6ff',
            border: '1px solid #bfdbfe',
            marginBottom: 18,
          }}
        >
          <strong style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <ShieldCheck size={18} />
            Tahtaya özel güvenli bağlantı
          </strong>

          <p style={{ marginBottom: 0 }}>
            Her tahta için ayrı bir anahtar üretilir. Aynı Pardus
            imajını birden fazla tahtaya kurabilirsin; her tahta
            kendi MAC adresi ve cihaz kimliğiyle tanınır.
          </p>
        </div>

        {board.agent_configured && !token && (
          <div
            style={{
              padding: 14,
              borderRadius: 8,
              background: '#fef3c7',
              border: '1px solid #fcd34d',
              marginBottom: 18,
            }}
          >
            <strong>Bu tahta için daha önce anahtar üretilmiş.</strong>
            <p style={{ marginBottom: 0 }}>
              {board.last_seen
                ? `Son bağlantı: ${new Date(board.last_seen).toLocaleString('tr-TR')}`
                : 'Tahta henüz sunucuya bağlantı bildirmemiş.'}
            </p>
            <p style={{ marginBottom: 0 }}>
              Mevcut anahtar güvenlik nedeniyle tekrar gösterilemez.
              Yeni anahtar üretmek mevcut anahtarı geçersiz kılar.
            </p>
          </div>
        )}

        {!token && (
          <div>
            <p>
              {board.agent_configured
                ? 'Gerekliyse yeni bir ajan anahtarı üretebilirsin.'
                : 'Kuruluma başlamadan önce bu tahta için ajan anahtarı üret.'}
              {' '}Anahtar yalnızca oluşturulduğu anda gösterilir.
            </p>

            <button
              className="primary-button"
              onClick={generateToken}
              disabled={loading}
            >
              <KeyRound size={17} />
              {loading
                ? 'Anahtar oluşturuluyor...'
                : 'Yeni Ajan Anahtarı Üret'}
            </button>
          </div>
        )}

        {token && (
          <div>
            <label>
              Tahtaya özel ajan anahtarı
              <textarea
                readOnly
                value={token}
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
              onClick={copyToken}
              style={{ marginTop: 10 }}
            >
              <Copy size={16} />
              {copied ? 'Kopyalandı' : 'Anahtarı Kopyala'}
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
              <strong>Önemli güvenlik uyarısı</strong>
              <p style={{ marginBottom: 0 }}>
                Bu anahtarı güvenli şekilde sakla. Pencereyi kapattığında
                panel anahtarı tekrar gösteremez. Yeni anahtar üretirsen
                eski anahtar geçersiz olur.
              </p>
            </div>

            <h3 style={{ marginTop: 22 }}>Pardus tahtasına kurulum</h3>

            <ol style={{ paddingLeft: 22, lineHeight: 1.8 }}>
              <li>
                Projenin dosyalarını Pardus tahtasına indir veya kopyala.
              </li>
              <li>
                Proje klasörünü aç ve terminali bu klasörde başlat.
              </li>
              <li>
                Kurulum komutunu çalıştır:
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
              </li>
              <li>
                Kurulum sorularında sunucu adresini ve yukarıdaki
                tahtaya özel anahtarı gir.
              </li>
            </ol>

            <p>
              Kurulum tamamlandıktan sonra ajan sunucuya bağlanır.
              Tahtanın IP adresi, işletim sistemi ve donanım bilgileri
              bağlantı geldikçe panele aktarılır.
            </p>
          </div>
        )}

        {error && (
          <div className="message-box error-message" style={{ marginTop: 14 }}>
            {error}
          </div>
        )}

        <div className="modal-actions">
          <button
            className="secondary-button"
            onClick={onClose}
          >
            Kapat
          </button>
        </div>
      </div>
    </div>
  );
}
