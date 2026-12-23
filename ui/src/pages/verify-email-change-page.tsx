import { CheckCircle2, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { AuthLayout } from "@/auth/auth-layout";
import { verifyEmailChangeRequest } from "@/lib/auth-session";

export function VerifyEmailChangePage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [status, setStatus] = useState<"loading" | "ok" | "error">(
    token ? "loading" : "error",
  );
  const [detail, setDetail] = useState(
    token
      ? "Verifying your new email…"
      : "This verification link is missing a token.",
  );

  useEffect(() => {
    if (!token) return;
    let active = true;
    verifyEmailChangeRequest(token)
      .then((result) => {
        if (!active) return;
        setStatus("ok");
        setDetail(result.detail || "Your email has been updated.");
      })
      .catch((error: unknown) => {
        if (!active) return;
        setStatus("error");
        setDetail(
          error instanceof Error
            ? error.message
            : "Email change verification failed.",
        );
      });
    return () => {
      active = false;
    };
  }, [token]);

  return (
    <AuthLayout
      eyebrow="Account security"
      title={status === "ok" ? "Email updated" : "Verify email change"}
      description={detail}
      footer={
        <Link
          to="/login"
          className="font-medium text-primary underline-offset-4 hover:underline"
        >
          Sign in with your new email
        </Link>
      }
    >
      <div
        className={`flex items-start gap-3 rounded-xl border px-4 py-4 text-[11px] leading-5 ${
          status === "ok"
            ? "border-success/20 bg-success/10 text-success"
            : status === "error"
              ? "border-critical/20 bg-critical/10 text-critical"
              : "border-info/20 bg-info/10 text-info"
        }`}
      >
        {status === "ok" ? (
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
        ) : status === "error" ? (
          <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
        ) : (
          <span className="mt-1 h-3 w-3 shrink-0 animate-spin rounded-full border-2 border-current border-t-transparent" />
        )}
        <p>{detail}</p>
      </div>
    </AuthLayout>
  );
}
