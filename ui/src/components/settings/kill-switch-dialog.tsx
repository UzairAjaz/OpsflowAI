import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Spinner } from "@/components/ui/spinner";
import { Textarea } from "@/components/ui/textarea";

type KillSwitchDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  actionLabel: string;
  destructive?: boolean;
  pending?: boolean;
  onConfirm: (reason: string) => Promise<void>;
};

export function KillSwitchDialog({
  open,
  onOpenChange,
  title,
  description,
  actionLabel,
  destructive = false,
  pending = false,
  onConfirm,
}: KillSwitchDialogProps) {
  const [reason, setReason] = useState("");

  useEffect(() => {
    if (open) setReason("");
  }, [open]);

  async function handleConfirm() {
    try {
      await onConfirm(reason.trim());
      onOpenChange(false);
    } catch {
      // The caller surfaces the API error as a toast.
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>

        <div className="space-y-2">
          <Label htmlFor="kill-switch-reason">Reason (optional)</Label>
          <Textarea
            id="kill-switch-reason"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            placeholder="e.g. Pausing while investigating a suspicious log source"
            maxLength={1000}
          />
          <p className="text-[11px] text-muted-foreground">
            The change and reason are recorded in the audit log.
          </p>
        </div>

        <DialogFooter>
          <Button
            variant="outline"
            onClick={() => onOpenChange(false)}
            disabled={pending}
          >
            Cancel
          </Button>
          <Button
            variant={destructive ? "destructive" : "default"}
            onClick={handleConfirm}
            disabled={pending}
          >
            {pending ? <Spinner /> : null}
            {actionLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
