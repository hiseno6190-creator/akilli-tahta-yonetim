import { ShieldCheck, X } from 'lucide-react';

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

export default function AgentEnrollmentModal({
  board,
  onClose,
}: AgentEnrollmentModalProps) {
  return (
    <div className="modal-backdrop">
      <div className="device-modal">
        <div className="modal-heading">
          <div>
            <h2>
              <ShieldCheck
                size={20}
                style={{ verticalAlign: 'middle', marginRight: 8 }}
              />
              Otomatik Ajan Bağlantısı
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

        <div style={{ marginTop: 18, lineHeight: 1.7 }}>
          <strong>İlk kayıt tamamen otomatik yapılır.</strong>
          <p>
            Ajan içeren Pardus imajı tahtaya yüklendikten ve tahta açıldıktan
            sonra ajan okulun yönetim sunucusunu otomatik bulur. Tahtaya özel
            anahtarını oluşturur, sunucu sertifikasını kaydeder ve cihazı
            yönetim paneline kaydeder.
          </p>
          <p>
            Kayıt kodu, sertifika dosyası, sunucu adresi veya kullanıcı
            müdahalesi gerekmez. Her tahta kendi özel anahtarını ilk açılışta
            üretir; bu anahtar ortak imajın içinde bulunmaz.
          </p>
          <p>
            Bağlantı henüz kurulmadıysa tahta açıldıktan sonra ajan servisi
            sunucuyu yeniden aramaya devam eder.
          </p>
        </div>

        <div className="modal-actions">
          <button className="secondary-button" onClick={onClose}>
            Kapat
          </button>
        </div>
      </div>
    </div>
  );
}
