"use client";

import type { CSSProperties } from "react";

import type { FengXiaoxianState } from "@/types";

type AvatarSize = "small" | "medium" | "large" | number;

const SIZE_PX: Record<Exclude<AvatarSize, number>, number> = {
  small: 42,
  medium: 58,
  large: 84
};

const STATE_TONE: Record<
  FengXiaoxianState,
  {
    shell: string;
    eye: string;
    glow: string;
    label: string;
    ringClass: string;
  }
> = {
  idle: {
    shell: "#22d3ee",
    eye: "#67e8f9",
    glow: "rgba(34, 211, 238, 0.36)",
    label: "idle",
    ringClass: "fx-ring-idle"
  },
  thinking: {
    shell: "#38bdf8",
    eye: "#bae6fd",
    glow: "rgba(56, 189, 248, 0.48)",
    label: "thinking",
    ringClass: "fx-ring-thinking"
  },
  querying: {
    shell: "#34d399",
    eye: "#a7f3d0",
    glow: "rgba(52, 211, 153, 0.5)",
    label: "querying",
    ringClass: "fx-ring-querying"
  },
  analyzing: {
    shell: "#60a5fa",
    eye: "#93c5fd",
    glow: "rgba(96, 165, 250, 0.5)",
    label: "analyzing",
    ringClass: "fx-ring-analyzing"
  },
  warning: {
    shell: "#f59e0b",
    eye: "#fde68a",
    glow: "rgba(245, 158, 11, 0.58)",
    label: "warning",
    ringClass: "fx-ring-warning"
  },
  done: {
    shell: "#2dd4bf",
    eye: "#86efac",
    glow: "rgba(45, 212, 191, 0.5)",
    label: "done",
    ringClass: "fx-ring-done"
  }
};

function sizeToPx(size: AvatarSize) {
  return typeof size === "number" ? size : SIZE_PX[size];
}

export function FengXiaoxianAvatar({
  state = "idle",
  size = "medium"
}: {
  state?: FengXiaoxianState;
  size?: AvatarSize;
}) {
  const px = sizeToPx(size);
  const tone = STATE_TONE[state];
  const unique = `fx-${state}-${px}`;

  return (
    <div
      className={`fx-avatar fx-avatar-${tone.label}`}
      style={
        {
          width: px,
          height: px,
          "--fx-shell": tone.shell,
          "--fx-eye": tone.eye,
          "--fx-glow": tone.glow
        } as CSSProperties
      }
      aria-label="风小险，电力交易风险哨兵"
    >
      <span className={`fx-outer-ring ${tone.ringClass}`} />
      <span className="fx-hover-wave" />
      <svg viewBox="0 0 96 96" className="fx-svg" role="img" aria-hidden="true">
        <defs>
          <radialGradient id={`${unique}-halo`} cx="50%" cy="45%" r="62%">
            <stop offset="0%" stopColor="var(--fx-shell)" stopOpacity="0.34" />
            <stop offset="68%" stopColor="#06111f" stopOpacity="0.88" />
            <stop offset="100%" stopColor="#020617" stopOpacity="1" />
          </radialGradient>
          <linearGradient id={`${unique}-face`} x1="14" x2="82" y1="12" y2="80">
            <stop stopColor="#0f2c3d" />
            <stop offset="0.48" stopColor="#082032" />
            <stop offset="1" stopColor="#07111f" />
          </linearGradient>
          <linearGradient id={`${unique}-rim`} x1="12" x2="84" y1="20" y2="76">
            <stop stopColor="#67e8f9" />
            <stop offset="0.52" stopColor="#2dd4bf" />
            <stop offset="1" stopColor="#fde68a" />
          </linearGradient>
          <linearGradient id={`${unique}-shield`} x1="33" x2="63" y1="54" y2="88">
            <stop stopColor="#11263b" />
            <stop offset="1" stopColor="#0f766e" />
          </linearGradient>
          <filter id={`${unique}-soft-glow`} x="-40%" y="-40%" width="180%" height="180%">
            <feGaussianBlur stdDeviation="2.6" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        <circle cx="48" cy="48" r="43" fill={`url(#${unique}-halo)`} />

        <g className="fx-data-particles" opacity="0.95">
          <circle cx="18" cy="29" r="1.5" fill="#67e8f9" />
          <circle cx="78" cy="35" r="1.2" fill="#34d399" />
          <circle cx="20" cy="67" r="1.1" fill="#fde68a" />
          <path d="M14 48h8m52 0h8M23 22l4 4m42-4-4 4" stroke="var(--fx-shell)" strokeWidth="1.4" strokeLinecap="round" />
        </g>

        <g className="fx-antenna" filter={`url(#${unique}-soft-glow)`}>
          <path d="M48 17V8" stroke="var(--fx-shell)" strokeWidth="2.6" strokeLinecap="round" />
          <circle cx="48" cy="6" r="3" fill="#06111f" stroke="var(--fx-shell)" strokeWidth="2" />
          <path className="fx-signal fx-signal-a" d="M39 10c3-5 15-5 18 0" fill="none" stroke="var(--fx-shell)" strokeWidth="1.5" strokeLinecap="round" />
          <path className="fx-signal fx-signal-b" d="M34 6c6-8 22-8 28 0" fill="none" stroke="var(--fx-shell)" strokeWidth="1.1" strokeLinecap="round" />
        </g>

        <g className="fx-head">
          <path
            d="M20 38c0-12 8-20 20-20h16c12 0 20 8 20 20v15c0 12-8 20-20 20H40c-12 0-20-8-20-20V38Z"
            fill={`url(#${unique}-face)`}
            stroke={`url(#${unique}-rim)`}
            strokeWidth="2.4"
          />
          <path d="M24 38c1-9 8-15 18-15h12c10 0 17 6 18 15" fill="none" stroke="#e0f2fe" strokeOpacity="0.18" strokeWidth="2" />
          <rect x="27" y="35" width="42" height="18" rx="9" fill="#020617" stroke="var(--fx-shell)" strokeOpacity="0.7" strokeWidth="1.4" />
          <path className="fx-eye-scan" d="M29 44h38" stroke="#ffffff" strokeWidth="1.1" strokeLinecap="round" opacity="0.58" />
          <g filter={`url(#${unique}-soft-glow)`}>
            <ellipse className="fx-eye fx-eye-left" cx="38" cy="44" rx="5.2" ry="3.6" fill="var(--fx-eye)" />
            <ellipse className="fx-eye fx-eye-right" cx="58" cy="44" rx="5.2" ry="3.6" fill="var(--fx-eye)" />
          </g>
          <path d="M39 57h18" stroke="#a7f3d0" strokeOpacity="0.85" strokeWidth="2" strokeLinecap="round" />
          <path className="fx-waveform" d="M28 62h6l3-5 4 10 4-8 3 3h20" fill="none" stroke="var(--fx-shell)" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
        </g>

        <g className="fx-shield" filter={`url(#${unique}-soft-glow)`}>
          <path d="M48 66 64 60v9c0 10-6 16-16 19-10-3-16-9-16-19v-9l16 6Z" fill={`url(#${unique}-shield)`} stroke="var(--fx-shell)" strokeWidth="2" />
          <path className="fx-bolt" d="m51 67-8 11h7l-3 8 10-13h-7l1-6Z" fill="#fde68a" />
        </g>

        <g className="fx-side-bars">
          <path d="M14 40c-5 2-7 7-7 12s2 10 7 12" fill="none" stroke="var(--fx-shell)" strokeWidth="2" strokeLinecap="round" opacity="0.72" />
          <path d="M82 40c5 2 7 7 7 12s-2 10-7 12" fill="none" stroke="var(--fx-shell)" strokeWidth="2" strokeLinecap="round" opacity="0.72" />
        </g>
      </svg>
      <span className="fx-status-dot" />

      <style jsx>{`
        .fx-avatar {
          --fx-shell: #22d3ee;
          --fx-eye: #67e8f9;
          --fx-glow: rgba(34, 211, 238, 0.36);
          position: relative;
          display: inline-flex;
          flex-shrink: 0;
          align-items: center;
          justify-content: center;
          border-radius: 999px;
          background:
            radial-gradient(circle at 50% 48%, rgba(8, 47, 73, 0.78), rgba(2, 6, 23, 0.96) 68%),
            linear-gradient(135deg, rgba(34, 211, 238, 0.16), rgba(16, 185, 129, 0.1));
          box-shadow:
            0 0 0 1px rgba(103, 232, 249, 0.2),
            0 0 26px var(--fx-glow),
            inset 0 0 18px rgba(15, 23, 42, 0.9);
          transition: transform 180ms ease, filter 180ms ease, box-shadow 180ms ease;
          animation: fx-breathe 3.6s ease-in-out infinite;
        }

        .fx-avatar:hover {
          transform: scale(1.06);
          filter: saturate(1.12);
        }

        .fx-avatar:hover .fx-hover-wave {
          opacity: 1;
          animation: fx-ripple 1.4s ease-out infinite;
        }

        .fx-svg {
          position: relative;
          z-index: 2;
          width: 100%;
          height: 100%;
          overflow: visible;
        }

        .fx-outer-ring,
        .fx-hover-wave {
          position: absolute;
          inset: -4px;
          border-radius: 999px;
          border: 1px solid color-mix(in srgb, var(--fx-shell) 74%, transparent);
          pointer-events: none;
        }

        .fx-hover-wave {
          opacity: 0;
          inset: -6px;
        }

        .fx-ring-idle {
          opacity: 0.5;
          animation: fx-ring-scan 4s linear infinite;
        }

        .fx-ring-thinking,
        .fx-ring-querying,
        .fx-ring-analyzing {
          opacity: 0.78;
          border-style: dashed;
          animation: fx-spin 2.6s linear infinite;
        }

        .fx-ring-warning {
          opacity: 0.92;
          border-color: rgba(245, 158, 11, 0.78);
          animation: fx-warning-pulse 1.15s ease-in-out infinite;
        }

        .fx-ring-done {
          opacity: 0.8;
          animation: fx-done-flash 1.8s ease-out 1;
        }

        .fx-status-dot {
          position: absolute;
          right: 3%;
          top: 4%;
          z-index: 3;
          width: 18%;
          height: 18%;
          border-radius: 999px;
          background: var(--fx-eye);
          border: 1px solid #020617;
          box-shadow: 0 0 10px var(--fx-glow);
        }

        .fx-eye-scan {
          animation: fx-eye-scan 2.8s ease-in-out infinite;
        }

        .fx-eye {
          animation: fx-eye-pulse 2.8s ease-in-out infinite;
        }

        .fx-data-particles {
          animation: fx-particles 2.8s ease-in-out infinite;
        }

        .fx-signal-a,
        .fx-signal-b {
          opacity: 0.2;
        }

        .fx-avatar-thinking .fx-signal-a,
        .fx-avatar-thinking .fx-signal-b {
          animation: fx-signal 1.4s ease-in-out infinite;
        }

        .fx-avatar-querying .fx-data-particles {
          animation: fx-data-flow 1.2s linear infinite;
        }

        .fx-avatar-analyzing .fx-waveform {
          stroke-dasharray: 9 5;
          animation: fx-wave 1s linear infinite;
        }

        .fx-avatar-warning .fx-shield {
          animation: fx-shield-warning 1s ease-in-out infinite;
        }

        .fx-avatar-done .fx-head {
          animation: fx-nod 1.1s ease-out 1;
        }

        .fx-avatar-done .fx-bolt {
          animation: fx-bolt-flash 1.1s ease-out 1;
        }

        @keyframes fx-breathe {
          0%, 100% { box-shadow: 0 0 0 1px rgba(103, 232, 249, 0.18), 0 0 20px var(--fx-glow), inset 0 0 18px rgba(15, 23, 42, 0.9); }
          50% { box-shadow: 0 0 0 1px rgba(103, 232, 249, 0.32), 0 0 30px var(--fx-glow), inset 0 0 20px rgba(15, 23, 42, 0.9); }
        }

        @keyframes fx-ring-scan {
          to { transform: rotate(360deg); }
        }

        @keyframes fx-spin {
          to { transform: rotate(360deg); }
        }

        @keyframes fx-ripple {
          0% { transform: scale(0.96); opacity: 0.45; }
          100% { transform: scale(1.28); opacity: 0; }
        }

        @keyframes fx-warning-pulse {
          0%, 100% { transform: scale(1); box-shadow: 0 0 0 rgba(245, 158, 11, 0.1); }
          50% { transform: scale(1.08); box-shadow: 0 0 18px rgba(245, 158, 11, 0.45); }
        }

        @keyframes fx-done-flash {
          0% { transform: scale(0.94); opacity: 0.55; }
          35% { transform: scale(1.1); opacity: 1; }
          100% { transform: scale(1); opacity: 0.78; }
        }

        @keyframes fx-eye-scan {
          0%, 100% { transform: translateY(-3px); opacity: 0.26; }
          50% { transform: translateY(3px); opacity: 0.72; }
        }

        @keyframes fx-eye-pulse {
          0%, 100% { opacity: 0.88; }
          50% { opacity: 1; filter: drop-shadow(0 0 5px var(--fx-eye)); }
        }

        @keyframes fx-particles {
          0%, 100% { opacity: 0.65; }
          50% { opacity: 1; }
        }

        @keyframes fx-signal {
          0%, 100% { opacity: 0.18; transform: translateY(1px); }
          50% { opacity: 0.92; transform: translateY(-1px); }
        }

        @keyframes fx-data-flow {
          from { transform: translateY(-1px); opacity: 0.5; }
          to { transform: translateY(2px); opacity: 1; }
        }

        @keyframes fx-wave {
          to { stroke-dashoffset: -28; }
        }

        @keyframes fx-shield-warning {
          0%, 100% { filter: drop-shadow(0 0 2px rgba(245, 158, 11, 0.3)); }
          50% { filter: drop-shadow(0 0 9px rgba(245, 158, 11, 0.86)); }
        }

        @keyframes fx-nod {
          0%, 100% { transform: translateY(0); }
          35% { transform: translateY(2px); }
          65% { transform: translateY(-1px); }
        }

        @keyframes fx-bolt-flash {
          0%, 100% { opacity: 1; }
          35% { opacity: 0.55; }
          60% { opacity: 1; filter: drop-shadow(0 0 8px #fde68a); }
        }
      `}</style>
    </div>
  );
}
