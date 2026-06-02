import { AlertTriangle } from "lucide-react";
import { Modal } from "./Modal";

interface ConfirmDialogProps {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  description?: string;
  errorMessage?: string | null;
  confirmText?: string;
  cancelText?: string;
  variant?: "default" | "danger";
  loading?: boolean;
}

export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  description,
  errorMessage,
  confirmText = "确认",
  cancelText = "取消",
  variant = "default",
  loading = false,
}: ConfirmDialogProps) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      width="sm"
    >
      <div className="flex flex-col items-center text-center">
        <div
          className={cn(
            "mb-4 flex h-12 w-12 items-center justify-center rounded-full",
            variant === "danger"
              ? "bg-red-500/10"
              : "bg-blue-500/10"
          )}
        >
          <AlertTriangle
            className={cn(
              "h-6 w-6",
              variant === "danger" ? "text-red-600" : "text-blue-600"
            )}
          />
        </div>
        <h3 className="text-base font-semibold">{title}</h3>
        {description && (
          <p className="mt-2 text-sm text-muted-foreground">{description}</p>
        )}
        {errorMessage && (
          <p className="mt-3 rounded-lg border border-red-500/20 bg-red-500/5 px-3 py-2 text-sm text-red-600">
            {errorMessage}
          </p>
        )}
      </div>
      <div className="mt-6 flex items-center justify-center gap-3">
        <button
          onClick={onClose}
          disabled={loading}
          className="w-full rounded-lg border border-border bg-card px-4 py-2 text-sm font-medium transition-colors hover:bg-accent"
        >
          {cancelText}
        </button>
        <button
          onClick={onConfirm}
          disabled={loading}
          className={cn(
            "w-full rounded-lg px-4 py-2 text-sm font-medium text-primary-foreground shadow-sm transition-colors disabled:cursor-not-allowed disabled:opacity-50",
            variant === "danger"
              ? "bg-red-600 hover:bg-red-700"
              : "bg-primary hover:bg-primary/90"
          )}
        >
          {loading ? "处理中..." : confirmText}
        </button>
      </div>
    </Modal>
  );
}

function cn(...classes: (string | undefined | false | null)[]): string {
  return classes.filter(Boolean).join(" ");
}
