import { ArrowLeft, Mail } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";

import { AuthLayout } from "@/auth/auth-layout";
import { CopyButton } from "@/components/copy-button";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Spinner } from "@/components/ui/spinner";
import { forgotPasswordRequest } from "@/lib/auth-session";

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const [actionUrl, setActionUrl] = useState<string | null>(null);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setPending(true);
    try {
      const result = await forgotPasswordRequest(email.trim());
      setMessage(result.detail);
      setActionUrl(result.action_url);
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Could not request a password reset.",
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout
      eyebrow="Account recovery"
      title="Reset your password"
      description="We will send a one-time link if an account exists for this email."
      footer={
        <Link
          to="/login"
          className="inline-flex items-center gap-1 font-medium text-primary underline-offset-4 hover:underline"
        >
          <ArrowLeft className="h-3 w-3" />
          Back to sign in
        </Link>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        <div className="space-y-1.5">
          <Label htmlFor="forgot-email">Email</Label>
          <div className="relative">
            <Mail className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              id="forgot-email"
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="you@company.com"
              autoComplete="email"
              className="pl-9"
              required
            />
          </div>
        </div>

        {message ? (
          <div className="rounded-lg border border-success/20 bg-success/10 px-3 py-2 text-[11px] leading-5 text-success">
            {message}
            {actionUrl ? (
              <div className="mt-2 flex items-center gap-2">
                <code className="min-w-0 truncate text-[10px]">{actionUrl}</code>
                <CopyButton value={actionUrl} label="Copy reset link" />
              </div>
            ) : null}
          </div>
        ) : null}

        {error ? (
          <p className="rounded-lg border border-critical/20 bg-critical/10 px-3 py-2 text-[11px] leading-5 text-critical">
            {error}
          </p>
        ) : null}

        <Button type="submit" className="w-full" disabled={pending}>
          {pending ? <Spinner /> : null}
          {pending ? "Sending…" : "Send reset link"}
        </Button>
      </form>
    </AuthLayout>
  );
}
