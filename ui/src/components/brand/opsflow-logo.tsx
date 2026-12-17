import { useId } from "react";

import { cn } from "@/lib/utils";

type OpsFlowLogoProps = {
  variant?: "full" | "mark";
  className?: string;
  markClassName?: string;
  wordmarkClassName?: string;
};

export function OpsFlowMark({ className }: { className?: string }) {
  const id = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const gradientId = `opsflow-mark-gradient-${id}`;
  const glowId = `opsflow-mark-glow-${id}`;

  return (
    <svg
      viewBox="0 0 132 96"
      aria-hidden="true"
      focusable="false"
      className={cn("h-8 w-auto shrink-0 overflow-visible", className)}
    >
      <defs>
        <linearGradient id={gradientId} x1="32" y1="48" x2="102" y2="48" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#A855F7" />
          <stop offset="48%" stopColor="#3B82F6" />
          <stop offset="100%" stopColor="#22D3EE" />
        </linearGradient>
        <filter id={glowId} x="-60%" y="-60%" width="220%" height="220%">
          <feGaussianBlur stdDeviation="4" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      {/* Three incoming streams */}
      <g
        fill="none"
        stroke="currentColor"
        strokeWidth="6.5"
        strokeLinecap="round"
      >
        <path d="M3 24 H34" />
        <path d="M3 48 H34" />
        <path d="M3 72 H34" />
      </g>

      {/* Outer white flow ring, open on the right for the output signal */}
      <path
        d="M82 10 H49 L27 48 L49 86 H82"
        fill="none"
        stroke="currentColor"
        strokeWidth="6.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {/* Inner gradient hexagon */}
      <path
        d="M55 27 L77 40 V56 L55 69 L33 56 V40 Z"
        fill="none"
        stroke={`url(#${gradientId})`}
        strokeWidth="6.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {/* Output signal */}
      <path
        d="M77 48 H95 C103 48 103 35 111 35 H116"
        fill="none"
        stroke={`url(#${gradientId})`}
        strokeWidth="6.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle
        cx="122"
        cy="35"
        r="5.2"
        fill="#22D3EE"
        filter={`url(#${glowId})`}
      />
    </svg>
  );
}

export function OpsFlowLogo({
  variant = "full",
  className,
  markClassName,
  wordmarkClassName,
}: OpsFlowLogoProps) {
  return (
    <span
      className={cn("inline-flex items-center text-foreground", className)}
      aria-label="OpsFlow AI"
      role="img"
    >
      <OpsFlowMark
        className={cn(
          variant === "mark" ? "h-8" : "h-9",
          markClassName,
        )}
      />
      {variant === "full" ? (
        <span
          className={cn(
            "ml-2 flex shrink-0 items-start leading-none",
            wordmarkClassName,
          )}
        >
          <span className="font-bold tracking-[-0.045em]">OpsFlow</span>
          <span className="opsflow-wordmark-ai ml-0.5 mt-[0.08em] text-[0.52em] font-extrabold tracking-[-0.02em]">
            AI
          </span>
        </span>
      ) : null}
    </span>
  );
}
