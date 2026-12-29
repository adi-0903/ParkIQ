interface ParkIQLogoProps {
  size?: number;
  showText?: boolean;
  subtitle?: string;
}

export default function ParkIQLogo({
  size = 30,
  showText = true,
  subtitle,
}: ParkIQLogoProps) {
  return (
    <span className="parkiq-logo" style={{ display: "inline-flex", alignItems: "center", gap: 10 }}>
      <img
        src="/parkiq-logo.png"
        alt="ParkIQ logo"
        width={size}
        height={size}
        style={{
          width: size,
          height: size,
          borderRadius: Math.max(7, Math.round(size * 0.24)),
          objectFit: "cover",
          border: "1px solid rgba(56, 189, 248, 0.25)",
          boxShadow: "0 4px 18px rgba(14, 165, 233, 0.18)",
          flexShrink: 0,
        }}
      />
      {showText && (
        <span style={{ display: "flex", flexDirection: "column", lineHeight: 1.05 }}>
          <span
            style={{
              fontFamily: '"Inter", sans-serif',
              fontSize: size >= 34 ? "1.14rem" : "0.98rem",
              fontWeight: 600,
              letterSpacing: "-0.03em",
              color: "#f7f8f8",
            }}
          >
            Park
            <span
              style={{
                background: "linear-gradient(135deg, #22d3ee, #3b82f6 55%, #8b5cf6)",
                WebkitBackgroundClip: "text",
                WebkitTextFillColor: "transparent",
              }}
            >
              IQ
            </span>
          </span>
          {subtitle && (
            <span
              style={{
                fontFamily: '"JetBrains Mono", monospace',
                fontSize: "0.58rem",
                letterSpacing: "0.1em",
                color: "rgba(247,248,248,0.52)",
                marginTop: 2,
              }}
            >
              {subtitle}
            </span>
          )}
        </span>
      )}
    </span>
  );
}
