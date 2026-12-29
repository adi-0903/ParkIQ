import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { ParkIQWordmark } from "./ParkIQLogo";

interface SplashScreenProps {
  onComplete: () => void;
  durationMs?: number;
}

const EASE = [0.16, 1, 0.3, 1] as const;

const STAGES = [
  "INITIALIZING VISION ENGINE",
  "SYNCING CAMERA TELEMETRY",
  "SYSTEM READY",
];

export default function SplashScreen({
  onComplete,
  durationMs = 2400,
}: SplashScreenProps) {
  const [stageIdx, setStageIdx] = useState(0);

  useEffect(() => {
    const t1 = window.setTimeout(() => setStageIdx(1), Math.round(durationMs * 0.4));
    const t2 = window.setTimeout(() => setStageIdx(2), Math.round(durationMs * 0.8));
    const done = window.setTimeout(onComplete, durationMs);
    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
      window.clearTimeout(done);
    };
  }, [onComplete, durationMs]);

  return (
    <motion.div
      className="splash-screen"
      role="status"
      aria-label="Loading ParkIQ AI Parking Analytics"
      onClick={onComplete}
      initial={{ opacity: 1 }}
      exit={{ opacity: 0, scale: 1.02 }}
      transition={{ duration: 0.55, ease: EASE }}
    >
      {/* Atmospheric background glow + subtle hairline grid */}
      <div className="splash-grid-bg" aria-hidden="true" />
      <motion.div
        className="splash-backdrop-glow"
        aria-hidden="true"
        animate={{ scale: [1, 1.08, 1], opacity: [0.75, 1, 0.75] }}
        transition={{ duration: 4, repeat: Infinity, ease: "easeInOut" }}
      />

      {/* Architectural corner crop marks */}
      <div className="splash-corners" aria-hidden="true">
        <span className="ed-corner ed-tl" />
        <span className="ed-corner ed-tr" />
        <span className="ed-corner ed-bl" />
        <span className="ed-corner ed-br" />
      </div>

      {/* Coded animated brand lockup */}
      <div className="splash-lockup">
        <div className="splash-emblem-group">
          {/* Animated rising analytics bars */}
          <svg
            width="42"
            height="68"
            viewBox="0 0 42 68"
            fill="none"
            className="splash-bars"
            aria-hidden="true"
          >
            <defs>
              <linearGradient id="splashBarGrad" x1="0" y1="68" x2="0" y2="0" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stopColor="#1d4ed8" />
                <stop offset="60%" stopColor="#3b82f6" />
                <stop offset="100%" stopColor="#22d3ee" />
              </linearGradient>
            </defs>
            {[
              { x: 2, y: 42, h: 24, d: 0.12 },
              { x: 16, y: 26, h: 40, d: 0.22 },
              { x: 30, y: 10, h: 56, d: 0.32 },
            ].map((bar) => (
              <motion.rect
                key={bar.x}
                x={bar.x}
                y={bar.y}
                width="9"
                height={bar.h}
                rx="3"
                fill="url(#splashBarGrad)"
                style={{ originY: 1, transformBox: "fill-box" }}
                initial={{ scaleY: 0, opacity: 0 }}
                animate={{ scaleY: 1, opacity: 1 }}
                transition={{ duration: 0.65, delay: bar.d, ease: EASE }}
              />
            ))}
          </svg>

          {/* Emblem badge with subtle glowing pulse ring */}
          <motion.div
            className="splash-logo-frame"
            initial={{ opacity: 0, scale: 0.72, rotate: -6 }}
            animate={{ opacity: 1, scale: 1, rotate: 0 }}
            transition={{ type: "spring", stiffness: 260, damping: 20, delay: 0.05 }}
          >
            <motion.span
              className="splash-logo-ring"
              initial={{ scale: 0.9, opacity: 0.8 }}
              animate={{ scale: [1, 1.38], opacity: [0.5, 0] }}
              transition={{ duration: 1.8, repeat: Infinity, ease: "easeOut" }}
            />
            <img
              src="/parkiq-logo.png"
              alt="ParkIQ"
              className="splash-logo-icon"
            />
          </motion.div>
        </div>

        {/* Coded wordmark matching banner typography */}
        <div className="splash-wordmark-col">
          <motion.div
            className="splash-wordmark"
            initial={{ opacity: 0, x: -18 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.65, delay: 0.28, ease: EASE }}
          >
            <ParkIQWordmark height={68} />
          </motion.div>

          <div className="splash-tagline-row">
            <motion.span
              className="splash-rule"
              initial={{ scaleX: 0 }}
              animate={{ scaleX: 1 }}
              style={{ transformOrigin: "right center" }}
              transition={{ duration: 0.55, delay: 0.5, ease: EASE }}
            />
            <motion.span
              className="splash-tagline"
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.5, delay: 0.45, ease: EASE }}
            >
              AI Parking Analytics
            </motion.span>
            <motion.span
              className="splash-rule"
              initial={{ scaleX: 0 }}
              animate={{ scaleX: 1 }}
              style={{ transformOrigin: "left center" }}
              transition={{ duration: 0.55, delay: 0.5, ease: EASE }}
            />
          </div>
          <motion.p
            className="splash-slogan"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.65, ease: EASE }}
          >
            Every bay, accounted for in real time.
          </motion.p>
        </div>
      </div>

      {/* Bottom razor progress bar + status ticker */}
      <motion.div
        className="splash-loader"
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, delay: 0.45, ease: EASE }}
      >
        <div className="splash-track">
          <motion.div
            className="splash-fill"
            initial={{ scaleX: 0 }}
            animate={{ scaleX: 1 }}
            transition={{ duration: durationMs / 1000, ease: [0.22, 1, 0.36, 1] }}
          />
        </div>
        <div className="splash-meta mono">
          <motion.span
            key={stageIdx}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25 }}
          >
            {STAGES[stageIdx]}
          </motion.span>
          <span>CLICK TO SKIP</span>
        </div>
      </motion.div>
    </motion.div>
  );
}
