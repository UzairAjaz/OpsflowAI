import { AlertTriangle } from "lucide-react";
import { Component, type ErrorInfo, type ReactNode } from "react";

import { Button } from "@/components/ui/button";

type ErrorBoundaryState = {
  error: Error | null;
};

export class ErrorBoundary extends Component<
  { children: ReactNode },
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("UI error boundary", error, info);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="flex min-h-screen items-center justify-center bg-background p-6">
          <div className="w-full max-w-md rounded-lg border bg-card p-6">
            <div className="flex h-9 w-9 items-center justify-center rounded-md border bg-muted/40">
              <AlertTriangle className="h-4 w-4 text-muted-foreground" />
            </div>
            <h1 className="mt-4 text-base font-semibold">Something went wrong</h1>
            <p className="mt-1 text-sm leading-6 text-muted-foreground">
              The interface hit an unexpected error. Reload the page to try again.
            </p>
            <pre className="mt-3 max-h-32 overflow-auto rounded-md bg-muted p-3 text-[11px] text-muted-foreground">
              {this.state.error.message}
            </pre>
            <Button className="mt-4" onClick={() => window.location.reload()}>
              Reload
            </Button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
