import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "./index.css";

import {
  MutationCache,
  QueryCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { Toaster } from "sonner";

import { App } from "@/app";
import { AuthProvider } from "@/auth/auth-provider";
import { ErrorBoundary } from "@/components/error-boundary";
import { errorMessage, notifyError } from "@/lib/toast";
import {
  initializeTheme,
  ThemeProvider,
  useTheme,
} from "@/theme/theme-provider";

initializeTheme();

function AppToaster() {
  const { theme } = useTheme();
  return (
    <Toaster
      position="bottom-right"
      theme={theme}
      toastOptions={{
        classNames: {
          toast:
            "border border-border/80 bg-card/95 text-foreground shadow-panel backdrop-blur-md",
          title: "text-xs font-medium",
          description: "text-[11px] text-muted-foreground",
        },
      }}
    />
  );
}

const queryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (error) => notifyError(errorMessage(error)),
  }),
  mutationCache: new MutationCache({
    onError: (error) => notifyError(errorMessage(error)),
  }),
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
      staleTime: 10_000,
    },
  },
});

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <ThemeProvider>
            <AuthProvider>
              <App />
              <AppToaster />
            </AuthProvider>
          </ThemeProvider>
        </BrowserRouter>
      </QueryClientProvider>
    </ErrorBoundary>
  </React.StrictMode>,
);
