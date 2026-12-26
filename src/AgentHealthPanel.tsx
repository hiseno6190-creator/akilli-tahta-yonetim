import type { CSSProperties } from "react";
type HealthBoard = {
  id: number;
  board_name: string;
  mac_address: string;
  ip_address: string | null;
  operating_system: string | null;
  agent_version: string | null;
  status: string;
  agent_configured: boolean;
  last_seen: string | null;
  telemetry?: {
    cpu_percent: number;
    ram_percent: number;
    disk_percent: number;
    ram_gib: number;
    disk_gib: number;
    os_release: string;
    ahenk?: string | null;
  } | null;
};

type Props = {
  boards: HealthBoard[];
};

function formatLastSeen(value: string | null) {
  if (!value) return "Henüz bağlantı yok";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Tarih bilgisi okunamadı";
  }

  return date.toLocaleString("tr-TR");
}

function Metric({
  label,
  value,
  unit = "%",
}: {
  label: string;
  value: number | null | undefined;
  unit?: string;
}) {
  if (value === null || value === undefined) {
    return (
      <span style={{ color: "#94a3b8", fontSize: 12 }}>
        {label}: Veri yok
      </span>
    );
  }

  const warning = unit === "%" && value >= 85;

  return (
    <span
      style={{
        display: "inline-block",
        marginRight: 12,
        color: warning ? "#dc2626" : "inherit",
        fontWeight: warning ? 700 : 400,
        fontSize: 12,
      }}
    >
      {label}: {value.toFixed(1)}{unit}
    </span>
  );
}

function AgentHealthPanel({ boards }: Props) {
  const online = boards.filter(
    (board) => board.status === "online"
  );

  const configured = boards.filter(
    (board) => board.agent_configured
  );

  const withTelemetry = online.filter(
    (board) => board.telemetry
  );

  const withoutTelemetry = online.filter(
    (board) => !board.telemetry
  );

  const warnings = online.filter((board) => {
    const data = board.telemetry;

    return (
      data &&
      (
        data.cpu_percent >= 85 ||
        data.ram_percent >= 85 ||
        data.disk_percent >= 90 ||
        data.ahenk === "inactive" ||
        data.ahenk === "failed"
      )
    );
  });

  const average = (values: number[]) => {
    if (!values.length) return null;

    return values.reduce((sum, value) => sum + value, 0) /
      values.length;
  };

  const avgCpu = average(
    withTelemetry.map((board) => board.telemetry!.cpu_percent)
  );

  const avgRam = average(
    withTelemetry.map((board) => board.telemetry!.ram_percent)
  );

  const avgDisk = average(
    withTelemetry.map((board) => board.telemetry!.disk_percent)
  );

  const cardStyle: CSSProperties = {
    padding: 18,
    borderRadius: 12,
    border: "1px solid #e2e8f0",
    background: "transparent",
    minWidth: 0,
  };

  const titleStyle: CSSProperties = {
    display: "block",
    color: "#64748b",
    fontSize: 12,
    marginBottom: 8,
  };

  const numberStyle: CSSProperties = {
    display: "block",
    fontSize: 25,
    fontWeight: 750,
    color: "inherit",
  };

  return (
    <section style={{ marginTop: 28, marginBottom: 28 }}>
      <div className="section-heading">
        <div>
          <h2>Ajan Sağlık ve İzleme</h2>
          <span>
            Tahtalardan gelen son sistem bilgileri
          </span>
        </div>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(145px, 1fr))",
          gap: 12,
          marginBottom: 18,
        }}
      >
        <div style={cardStyle}>
          <span style={titleStyle}>Ajan anahtarı olan</span>
          <strong style={numberStyle}>
            {configured.length}/{boards.length}
          </strong>
        </div>

        <div style={cardStyle}>
          <span style={titleStyle}>Çevrim içi</span>
          <strong style={{ ...numberStyle, color: "#16a34a" }}>
            {online.length}
          </strong>
        </div>

        <div style={cardStyle}>
          <span style={titleStyle}>Sistem verisi gelen</span>
          <strong style={numberStyle}>
            {withTelemetry.length}
          </strong>
        </div>

        <div style={cardStyle}>
          <span style={titleStyle}>Dikkat gereken</span>
          <strong
            style={{
              ...numberStyle,
              color: warnings.length ? "#dc2626" : "#16a34a",
            }}
          >
            {warnings.length}
          </strong>
        </div>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
          gap: 12,
          marginBottom: 18,
        }}
      >
        <div style={cardStyle}>
          <span style={titleStyle}>Ortalama CPU kullanımı</span>
          <strong style={numberStyle}>
            {avgCpu === null ? "—" : `%${avgCpu.toFixed(1)}`}
          </strong>
        </div>

        <div style={cardStyle}>
          <span style={titleStyle}>Ortalama RAM kullanımı</span>
          <strong style={numberStyle}>
            {avgRam === null ? "—" : `%${avgRam.toFixed(1)}`}
          </strong>
        </div>

        <div style={cardStyle}>
          <span style={titleStyle}>Ortalama disk kullanımı</span>
          <strong style={numberStyle}>
            {avgDisk === null ? "—" : `%${avgDisk.toFixed(1)}`}
          </strong>
        </div>
      </div>

      {withoutTelemetry.length > 0 && (
        <div
          style={{
            padding: 13,
            marginBottom: 14,
            borderRadius: 8,
            background: "#fff7ed",
            color: "#9a3412",
            fontSize: 13,
          }}
        >
          {withoutTelemetry.length} çevrim içi tahtadan henüz
          sistem verisi alınmadı.
        </div>
      )}

      <div className="table-card">
        <div style={{ padding: 16 }}>
          <h3 style={{ margin: 0 }}>Tahta Sağlık Raporu</h3>
          <p style={{ color: "#64748b", fontSize: 12 }}>
            CPU %85, RAM %85 ve disk %90 üzeri değerler uyarı olarak gösterilir.
          </p>
        </div>

        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>TAHTA</th>
                <th>BAĞLANTI</th>
                <th>CPU / RAM / DİSK</th>
                <th>PARDUS / İŞLETİM SİSTEMİ</th>
                <th>AHENK</th>
                <th>AJAN SÜRÜMÜ</th>
                <th>SON GÖRÜLME</th>
              </tr>
            </thead>

            <tbody>
              {boards.length === 0 ? (
                <tr>
                  <td colSpan={7} className="empty-state">
                    Henüz kayıtlı tahta bulunmuyor.
                  </td>
                </tr>
              ) : (
                boards.map((board) => {
                  const data = board.telemetry;

                  return (
                    <tr key={board.id}>
                      <td>
                        <strong>{board.board_name}</strong>
                        <small style={{ display: "block" }}>
                          {board.mac_address}
                        </small>
                      </td>

                      <td>
                        <span
                          style={{
                            color:
                              board.status === "online"
                                ? "#16a34a"
                                : "#dc2626",
                            fontWeight: 700,
                          }}
                        >
                          {board.status === "online"
                            ? "Çevrim içi"
                            : "Çevrim dışı"}
                        </span>
                        <small style={{ display: "block" }}>
                          {board.ip_address || "IP yok"}
                        </small>
                      </td>

                      <td>
                        {data ? (
                          <>
                            <Metric label="CPU" value={data.cpu_percent} />
                            <Metric label="RAM" value={data.ram_percent} />
                            <Metric label="Disk" value={data.disk_percent} />
                            <small style={{ display: "block", color: "#64748b" }}>
                              RAM {data.ram_gib} GB · Disk {data.disk_gib} GB
                            </small>
                          </>
                        ) : (
                          <span style={{ color: "#94a3b8" }}>
                            Veri bekleniyor
                          </span>
                        )}
                      </td>

                      <td>
                        {data?.os_release ||
                          board.operating_system ||
                          "Belirtilmedi"}
                      </td>

                      <td>
                        {data?.ahenk === "active"
                          ? "Aktif"
                          : data?.ahenk === "inactive" ||
                              data?.ahenk === "failed"
                            ? "Çalışmıyor"
                            : data
                              ? "Bilinmiyor"
                              : "Veri yok"}
                      </td>

                      <td>{board.agent_version || "—"}</td>

                      <td>{formatLastSeen(board.last_seen)}</td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}

export default AgentHealthPanel;
