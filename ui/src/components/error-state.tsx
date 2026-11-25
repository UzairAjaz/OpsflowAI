import { AlertTriangle, RotateCw } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

type ErrorStateProps = {
  title?: string;
  message: string;
  onRetry?: () => void;
};

export function ErrorState({
  title = "Could not load this view",
  message,
  onRetry,
}: ErrorStateProps) {
  return (
    <Card className="flex flex-col items-start gap-3 p-5">
      <div className="flex h-8 w-8 items-center justify-center rounded-md border bg-muted/40">
        <AlertTriangle className="h-4 w-4 text-muted-foreground" />
      </div>
      <div>
        <p className="text-sm font-medium">{title}</p>
        <p className="mt-1 max-w-xl text-xs leading-5 text-muted-foreground">
          {message}
        </p>
      </div>
      {onRetry ? (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RotateCw className="h-3.5 w-3.5" />
          Retry
        </Button>
      ) : null}
    </Card>
  );
}
