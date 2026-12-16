import { toast } from "sonner";

const API_ERROR_ID = "opsflow-api-error";

export function notifySuccess(message: string): void {
  toast.success(message);
}

export function notifyInfo(message: string): void {
  toast.info(message);
}

export function notifyError(message: string): void {
  toast.error(message, { id: API_ERROR_ID });
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "The API request failed.";
}
