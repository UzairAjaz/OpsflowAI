import { ArrowLeft } from "lucide-react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";

export function NotFoundPage() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center text-center">
      <p className="font-mono text-[11px] font-medium uppercase tracking-[0.2em] text-primary">
        404
      </p>
      <h1 className="mt-3 text-2xl font-semibold tracking-[-0.03em]">
        Page not found
      </h1>
      <p className="mt-2 max-w-sm text-[13px] leading-6 text-muted-foreground">
        The page you requested does not exist in this workspace.
      </p>
      <Button asChild variant="outline" size="sm" className="mt-5">
        <Link to="/dashboard">
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to mission control
        </Link>
      </Button>
    </div>
  );
}
