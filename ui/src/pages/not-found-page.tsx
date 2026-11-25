import { ArrowLeft } from "lucide-react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";

export function NotFoundPage() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center text-center">
      <p className="text-[11px] font-medium uppercase tracking-[0.16em] text-muted-foreground">
        404
      </p>
      <h1 className="mt-2 text-xl font-semibold tracking-tight">Page not found</h1>
      <p className="mt-1 max-w-sm text-sm text-muted-foreground">
        The page you requested does not exist in this workspace.
      </p>
      <Button asChild variant="outline" size="sm" className="mt-4">
        <Link to="/dashboard">
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to dashboard
        </Link>
      </Button>
    </div>
  );
}
