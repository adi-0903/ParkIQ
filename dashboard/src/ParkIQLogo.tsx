interface ParkIQLogoProps {
  size?: number;
  showText?: boolean;
  subtitle?: string;
  tagline?: string;
}

export function ParkIQWordmark({ height = 28 }: { height?: number }) {
  const fontSize = Math.round(height * 0.96);
  return (
    <span
      role="img"
      aria-label="ParkIQ"
      style={{
        display: "inline-flex",
        alignItems: "baseline",
        fontFamily: '"Orbitron", "Inter", sans-serif',
        fontSize: `${fontSize}px`,
        fontWeight: 700,
        lineHeight: 1,
        letterSpacing: "-0.015em",
        whiteSpace: "nowrap",
        userSelect: "none",
      }}
    >
      <span
        style={{
          background: "linear-gradient(180deg, #ffffff 0%, #e5ecf6 58%, #aebbd0 100%)",
          WebkitBackgroundClip: "text",
          WebkitTextFillColor: "transparent",
        }}
      >
        Park
      </span>
      <span
        style={{
          background: "linear-gradient(135deg, #67e8f9 0%, #60a5fa 50%, #a78bfa 100%)",
          WebkitBackgroundClip: "text",
          WebkitTextFillColor: "transparent",
          marginLeft: "0.02em",
        }}
      >
        IQ
      </span>
    </span>
  );
}

export default function ParkIQLogo({
  size = 34,
  showText = true,
  subtitle,
  tagline,
}: ParkIQLogoProps) {
  const isHero = size >= 44;
  return (
    <span
      className="parkiq-logo"
      style={{ display: "inline-flex", alignItems: "center", gap: isHero ? 14 : 10 }}
    >
      <img
        src="/parkiq-logo.png"
        alt="ParkIQ logo"
        width={size}
        height={size}
        style={{
          width: size,
          height: size,
          borderRadius: Math.max(8, Math.round(size * 0.22)),
          objectFit: "cover",
          background: "#06090f",
          border: "1px solid rgba(56, 189, 248, 0.32)",
          boxShadow: isHero
            ? "0 0 24px rgba(56, 189, 248, 0.24), 0 8px 24px rgba(0, 0, 0, 0.55)"
            : "0 0 12px rgba(56, 189, 248, 0.2)",
          flexShrink: 0,
        }}
      />
      {showText && (
        <span style={{ display: "flex", flexDirection: "column", lineHeight: 1 }}>
          <ParkIQWordmark height={isHero ? 34 : 20} />
          {subtitle && (
            <span
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: isHero ? 8 : 5,
                marginTop: isHero ? 6 : 3,
                fontFamily: '"Inter", sans-serif',
                fontSize: isHero ? "0.66rem" : "0.54rem",
                fontWeight: 500,
                letterSpacing: isHero ? "0.14em" : "0.1em",
                color: "rgba(226, 232, 240, 0.78)",
                whiteSpace: "nowrap",
              }}
            >
              <span
                style={{
                  flex: 1,
                  minWidth: isHero ? 16 : 8,
                  height: 1,
                  background: "rgba(226, 232, 240, 0.4)",
                  display: "inline-block",
                }}
              />
              {subtitle}
              <span
                style={{
                  flex: 1,
                  minWidth: isHero ? 16 : 8,
                  height: 1,
                  background: "rgba(226, 232, 240, 0.4)",
                  display: "inline-block",
                }}
              />
            </span>
          )}
          {tagline && (
            <span
              style={{
                marginTop: isHero ? 7 : 3,
                fontFamily: '"Instrument Serif", Georgia, serif',
                fontStyle: "italic",
                fontSize: isHero ? "1.02rem" : "0.7rem",
                letterSpacing: "0.01em",
                color: "rgba(247, 248, 248, 0.84)",
                whiteSpace: "nowrap",
              }}
            >
              {tagline}
            </span>
          )}
        </span>
      )}
    </span>
  );
}
