import {
  GitPullRequest,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { OpsFlowLogo } from "@/components/brand/opsflow-logo";
import { ThemeToggle } from "@/components/theme-toggle";

type AuthLayoutProps = {
  eyebrow: string;
  title: string;
  description: string;
  children: ReactNode;
  footer: ReactNode;
};

const highlights = [
  {
    icon: Sparkles,
    title: "AI proposes, you decide",
    detail: "Every fix is generated locally, validated, and opened as a Draft PR.",
  },
  {
    icon: GitPullRequest,
    title: "Evidence before code",
    detail: "Routing, tests, CI, and verification are visible at every step.",
  },
  {
    icon: ShieldCheck,
    title: "Isolated by design",
    detail: "Workspace data, credentials, and kill switches stay tenant-scoped.",
  },
];

export function AuthLayout({
  eyebrow,
  title,
  description,
  children,
  footer,
}: AuthLayoutProps) {
  return (
    <div className="auth-layout min-h-screen bg-background lg:grid lg:grid-cols-[1.08fr_0.92fr]">
      <div className="relative hidden overflow-hidden border-r border-border/60 lg:flex lg:flex-col lg:justify-between lg:p-10">
        <div className="bg-grid auth-grid pointer-events-none absolute inset-0 opacity-50" />
        <div className="auth-orb pointer-events-none absolute -left-24 top-20 h-72 w-72 rounded-full bg-primary/20 blur-[110px]" />
        <div className="auth-orb auth-orb-highlight pointer-events-none absolute -right-20 bottom-0 h-72 w-72 rounded-full bg-highlight/10 blur-[110px]" />

        <Link to="/" className="auth-reveal relative flex items-center">
          <span className="auth-brand inline-flex">
            <OpsFlowLogo
              markClassName="h-11"
              wordmarkClassName="text-[27px]"
            />
          </span>
        </Link>

        <div className="relative max-w-lg">
          <p
            className="eyebrow auth-reveal text-primary"
            style={{ animationDelay: "90ms" }}
          >
            Zero-cost · local-first · human-approved
          </p>
          <h1
            className="auth-reveal mt-4 text-[40px] font-semibold leading-[1.05] tracking-[-0.045em]"
            style={{ animationDelay: "150ms" }}
          >
            Turn production errors into
            <span className="text-gradient"> reviewable fixes.</span>
          </h1>
          <p
            className="auth-reveal mt-5 max-w-md text-[13px] leading-6 text-muted-foreground"
            style={{ animationDelay: "220ms" }}
          >
            OpsFlow ingests real CloudWatch errors, resolves the deployed commit,
            asks a local coding model for a minimal patch, and opens a Draft PR
            for a human to review.
          </p>

          <div className="mt-8 space-y-2.5">
            {highlights.map((item, index) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.title}
                  className="auth-reveal flex items-start gap-3 rounded-xl border border-[color:var(--panel-border)] bg-card/80 px-3.5 py-3 backdrop-blur-sm transition-colors duration-200 hover:border-primary/25 hover:bg-card"
                  style={{ animationDelay: `${300 + index * 90}ms` }}
                >
                  <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-border/60 bg-surface/70 text-muted-foreground">
                    <Icon className="h-3.5 w-3.5" />
                  </span>
                  <div>
                    <p className="text-[11px] font-medium">{item.title}</p>
                    <p className="mt-0.5 text-[10px] leading-4 text-muted-foreground">
                      {item.detail}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div
          className="auth-reveal relative flex items-center gap-2 text-[10px] text-muted-foreground"
          style={{ animationDelay: "620ms" }}
        >
          <span className="live-dot" />
          Local control plane
        </div>
      </div>

      <div className="relative flex min-h-screen flex-col overflow-hidden">
        <div className="auth-orb auth-orb-highlight pointer-events-none absolute -right-24 top-[28%] h-80 w-80 rounded-full bg-primary/[0.06] blur-[110px]" />
        <div className="relative flex items-center justify-between border-b border-border/60 px-5 py-4 lg:border-0 lg:px-10 lg:py-6">
          <Link to="/" className="flex items-center lg:hidden">
            <OpsFlowLogo
              markClassName="h-7"
              wordmarkClassName="text-[17px]"
            />
          </Link>
          <div className="ml-auto">
            <ThemeToggle />
          </div>
        </div>

        <div className="relative flex flex-1 items-center justify-center px-5 py-8 sm:px-10">
          <div
            className="auth-reveal w-full max-w-[420px]"
            style={{ animationDelay: "80ms" }}
          >
            <p className="eyebrow">{eyebrow}</p>
            <h2 className="mt-2 text-[25px] font-semibold tracking-[-0.03em]">
              {title}
            </h2>
            <p className="mt-2 text-[12px] leading-5 text-muted-foreground">
              {description}
            </p>

            <div className="mt-7">{children}</div>
            <div className="mt-6 text-center text-[11px] text-muted-foreground">
              {footer}
            </div>
          </div>
        </div>

        <div className="hidden items-center justify-between border-t border-border/60 px-10 py-4 text-[10px] text-muted-foreground lg:flex">
          <span>OpsFlow v0.1.0</span>
          <span>Local-first GitOps remediation</span>
        </div>
      </div>
    </div>
  );
}
