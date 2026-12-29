import { useMemo, useState } from "react";
import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import ParkIQLogo from "./ParkIQLogo";
import { login, register } from "./api";
import type { AuthUser } from "./types";

interface AuthScreenProps {
  onAuthenticated: (user: AuthUser) => void;
}

const EASE = [0.16, 1, 0.3, 1] as const;

function getPasswordStrength(pw: string): { score: number; label: string } {
  let score = 0;
  if (pw.length >= 8) score += 1;
  if (pw.length >= 12) score += 1;
  if (/[0-9]/.test(pw) && /[A-Za-z]/.test(pw)) score += 1;
  if (/[^A-Za-z0-9]/.test(pw)) score += 1;

  if (score <= 1) return { score, label: "WEAK" };
  if (score === 2) return { score, label: "FAIR" };
  if (score === 3) return { score, label: "GOOD" };
  return { score, label: "STRONG" };
}

export default function AuthScreen({ onAuthenticated }: AuthScreenProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [agreeTerms, setAgreeTerms] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [phase, setPhase] = useState<"idle" | "loading" | "success">("idle");

  const strength = useMemo(() => getPasswordStrength(password), [password]);

  const switchMode = (next: "login" | "register") => {
    setError(null);
    setMode(next);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (mode === "register") {
      if (password !== confirmPassword) {
        setError("Passwords do not match.");
        return;
      }
      if (!agreeTerms) {
        setError("Accept the Security Policy to continue.");
        return;
      }
    }

    setPhase("loading");
    try {
      if (mode === "register") {
        await register(username.trim(), email.trim(), password);
      }
      const auth = await login(username.trim(), password);
      setPhase("success");
      window.setTimeout(() => onAuthenticated(auth), 520);
    } catch (err) {
      setPhase("idle");
      setError(err instanceof Error ? err.message : "Authentication failed");
    }
  };

  return (
    <MotionConfig reducedMotion="user">
      <div className="ed-auth-shell">
        {/* Left: Quiet editorial photography frame — zero clutter */}
        <aside className="ed-hero">
          <motion.img
            src="/hero-parking.jpg"
            alt="Aerial view of a smart-city parking deck and glass airport terminal at twilight"
            className="ed-hero-img"
            initial={{ scale: 1.06, opacity: 0.7 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ duration: 1.4, ease: EASE }}
          />
          <div className="ed-hero-vignette" />

          {/* Architectural hairline corner frame */}
          <div className="ed-frame-lines" aria-hidden="true">
            <span className="ed-corner ed-tl" />
            <span className="ed-corner ed-tr" />
            <span className="ed-corner ed-bl" />
            <span className="ed-corner ed-br" />
          </div>

          <div className="ed-hero-inner">
            <motion.header
              className="ed-hero-header"
              initial={{ opacity: 0, y: -10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, ease: EASE }}
            >
              <ParkIQLogo
                size={56}
                subtitle="AI Parking Analytics"
                tagline="Every bay, accounted for in real time."
              />
              <span className="ed-mono-meta">VISION ENGINE // V1.0</span>
            </motion.header>

            <div className="ed-hero-copy">
              <motion.p
                className="ed-eyebrow"
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.55, delay: 0.12, ease: EASE }}
              >
                <span className="ed-live-dot" />
                TERMINAL A · LIVE TELEMETRY
              </motion.p>

              <motion.h1
                className="ed-display-title"
                initial={{ opacity: 0, y: 18 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.7, delay: 0.2, ease: EASE }}
              >
                Zero-blindspot aerial <em>intelligence.</em>
              </motion.h1>

              <motion.div
                className="ed-hero-footer"
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.6, delay: 0.34, ease: EASE }}
              >
                <div className="ed-metric">
                  <span className="ed-metric-k">LATENCY</span>
                  <span className="ed-metric-v">42 ms</span>
                </div>
                <div className="ed-metric">
                  <span className="ed-metric-k">DETECTION</span>
                  <span className="ed-metric-v">YOLOv8s</span>
                </div>
                <div className="ed-metric">
                  <span className="ed-metric-k">SECURITY</span>
                  <span className="ed-metric-v">Argon2id</span>
                </div>
              </motion.div>
            </div>
          </div>
        </aside>

        {/* Right: Matte near-black architectural auth surface */}
        <main className="ed-pane">
          <div className="ed-pane-top">
            <span className="ed-mono-meta">ACCESS CONTROL</span>
            <span className="ed-mono-meta">TLS 1.3</span>
          </div>

          <motion.div
            layout
            transition={{ duration: 0.32, ease: EASE }}
            className="ed-card"
          >
            <AnimatePresence mode="wait">
              <motion.div
                key={mode}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.22, ease: EASE }}
                className="ed-card-head"
              >
                <h2 className="ed-card-title">
                  {mode === "login" ? (
                    <>
                      Welcome <em>back</em>
                    </>
                  ) : (
                    <>
                      Create <em>access</em>
                    </>
                  )}
                </h2>
                <p className="ed-card-sub">
                  {mode === "login"
                    ? "Sign in to monitor live parking decks and alerts."
                    : "Provision a new operator account for this workspace."}
                </p>
              </motion.div>
            </AnimatePresence>

            {/* Minimal hairline tab switcher */}
            <div className="ed-tabs" role="tablist" aria-label="Authentication mode">
              {(["login", "register"] as const).map((t) => {
                const active = mode === t;
                return (
                  <button
                    key={t}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    className={`ed-tab ${active ? "ed-tab-active" : ""}`}
                    onClick={() => switchMode(t)}
                  >
                    {t === "login" ? "Sign in" : "Create account"}
                    {active && (
                      <motion.span
                        layoutId="ed-tab-underline"
                        className="ed-tab-underline"
                        transition={{ type: "spring", stiffness: 520, damping: 38 }}
                      />
                    )}
                  </button>
                );
              })}
            </div>

            <AnimatePresence>
              {error && (
                <motion.div
                  className="ed-error"
                  initial={{ opacity: 0, y: -4 }}
                  animate={{ opacity: 1, y: 0, x: [0, -4, 4, -2, 2, 0] }}
                  exit={{ opacity: 0, y: -4 }}
                  transition={{ duration: 0.28 }}
                >
                  {error}
                </motion.div>
              )}
            </AnimatePresence>

            <form onSubmit={handleSubmit} className="ed-form">
              <div className="ed-field">
                <label htmlFor="ed-username">01 / USERNAME</label>
                <input
                  id="ed-username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder={mode === "login" ? "admin" : "alex_morgan"}
                  required
                  autoComplete="username"
                />
              </div>

              <AnimatePresence initial={false}>
                {mode === "register" && (
                  <motion.div
                    key="ed-email-wrap"
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: "auto" }}
                    exit={{ opacity: 0, height: 0 }}
                    transition={{ duration: 0.26, ease: EASE }}
                    style={{ overflow: "hidden" }}
                  >
                    <div className="ed-field">
                      <label htmlFor="ed-email">02 / WORK EMAIL</label>
                      <input
                        id="ed-email"
                        type="email"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder="name@company.com"
                        required
                        autoComplete="email"
                      />
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>

              <div className="ed-field">
                <div className="ed-label-row">
                  <label htmlFor="ed-password">
                    {mode === "register" ? "03 / PASSWORD" : "02 / PASSWORD"}
                  </label>
                  <button
                    type="button"
                    className="ed-inline-btn"
                    onClick={() => setShowPassword((v) => !v)}
                  >
                    {showPassword ? "HIDE" : "SHOW"}
                  </button>
                </div>
                <input
                  id="ed-password"
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  required
                  minLength={8}
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                />
                <AnimatePresence initial={false}>
                  {mode === "register" && password.length > 0 && (
                    <motion.div
                      className="ed-strength"
                      initial={{ opacity: 0 }}
                      animate={{ opacity: 1 }}
                      exit={{ opacity: 0 }}
                    >
                      <div className="ed-strength-line">
                        <motion.span
                          className="ed-strength-fill"
                          initial={{ scaleX: 0 }}
                          animate={{ scaleX: strength.score / 4 }}
                          transition={{ duration: 0.28, ease: EASE }}
                        />
                      </div>
                      <span className="ed-mono-meta">{strength.label}</span>
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>

              <AnimatePresence initial={false}>
                {mode === "register" && (
                  <motion.div
                    key="ed-confirm-wrap"
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: "auto" }}
                    exit={{ opacity: 0, height: 0 }}
                    transition={{ duration: 0.26, ease: EASE }}
                    style={{ overflow: "hidden" }}
                  >
                    <div className="ed-field">
                      <label htmlFor="ed-confirm">04 / CONFIRM PASSWORD</label>
                      <input
                        id="ed-confirm"
                        type={showPassword ? "text" : "password"}
                        value={confirmPassword}
                        onChange={(e) => setConfirmPassword(e.target.value)}
                        placeholder="••••••••"
                        required
                        minLength={8}
                        autoComplete="new-password"
                      />
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>

              <div className="ed-meta-row">
                {mode === "login" ? (
                  <span className="ed-mono-meta">ROLE-BASED ACCESS · ARGON2ID</span>
                ) : (
                  <label className="ed-check">
                    <input
                      type="checkbox"
                      checked={agreeTerms}
                      onChange={(e) => setAgreeTerms(e.target.checked)}
                    />
                    <span>I agree to the Security Policy &amp; Terms</span>
                  </label>
                )}
              </div>

              <motion.button
                type="submit"
                className={`ed-submit ${phase === "success" ? "ed-submit-ok" : ""}`}
                disabled={phase !== "idle"}
                whileTap={{ scale: 0.985 }}
                transition={{ duration: 0.14 }}
              >
                <AnimatePresence mode="wait">
                  {phase === "idle" && (
                    <motion.span
                      key="idle"
                      initial={{ opacity: 0, y: 4 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: -4 }}
                      transition={{ duration: 0.18 }}
                    >
                      {mode === "login" ? "Continue to console" : "Create workspace account"}
                    </motion.span>
                  )}
                  {phase === "loading" && (
                    <motion.span
                      key="loading"
                      className="ed-btn-row"
                      initial={{ opacity: 0 }}
                      animate={{ opacity: 1 }}
                      exit={{ opacity: 0 }}
                    >
                      <span className="ed-spinner" />
                      Verifying
                    </motion.span>
                  )}
                  {phase === "success" && (
                    <motion.span
                      key="ok"
                      className="ed-btn-row"
                      initial={{ opacity: 0, scale: 0.9 }}
                      animate={{ opacity: 1, scale: 1 }}
                    >
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
                        <motion.path
                          d="M5 12.5l4.5 4.5L19 7.5"
                          stroke="currentColor"
                          strokeWidth="2.4"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          initial={{ pathLength: 0 }}
                          animate={{ pathLength: 1 }}
                          transition={{ duration: 0.34, ease: EASE }}
                        />
                      </svg>
                      Authenticated
                    </motion.span>
                  )}
                </AnimatePresence>
              </motion.button>
            </form>
          </motion.div>

          <footer className="ed-pane-foot">
            <span className="ed-mono-meta">© 2026 ParkIQ</span>
            <span className="ed-mono-meta">Privacy · Security · Status</span>
          </footer>
        </main>
      </div>
    </MotionConfig>
  );
}
