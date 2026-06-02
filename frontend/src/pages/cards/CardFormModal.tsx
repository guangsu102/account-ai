import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { assetApi } from "@/api/asset";
import { cn } from "@/lib/utils";
import { XCircle, Loader2 } from "lucide-react";

interface CardFormModalProps {
  open: boolean;
  onClose: () => void;
  onSuccess: () => void;
}

export function CardFormModal({ open, onClose, onSuccess }: CardFormModalProps) {
  const [form, setForm] = useState({
    card_number: "",
    expiry_month: "",
    expiry_year: "",
    cvv: "",
    cardholder_name: "",
    billing_zip: "",
    billing_country: "",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState("");

  const createMutation = useMutation({
    mutationFn: assetApi.createCard,
    onSuccess: () => {
      onSuccess();
      onClose();
      setForm({
        card_number: "",
        expiry_month: "",
        expiry_year: "",
        cvv: "",
        cardholder_name: "",
        billing_zip: "",
        billing_country: "",
      });
      setErrors({});
      setServerError("");
    },
    onError: (err: { response?: { data?: { message?: string } } }) => {
      setServerError(
        err?.response?.data?.message || "创建失败，请检查输入"
      );
    },
  });

  if (!open) return null;

  const validate = () => {
    const e: Record<string, string> = {};
    if (!form.card_number || form.card_number.replace(/\D/g, "").length < 13) {
      e.card_number = "请输入 13-19 位卡号";
    }
    const month = parseInt(form.expiry_month);
    if (!month || month < 1 || month > 12) {
      e.expiry_month = "有效期月 1-12";
    }
    if (!form.expiry_year || parseInt(form.expiry_year) < 2026) {
      e.expiry_year = "有效期年格式不正确";
    }
    if (!form.cvv || form.cvv.length < 3) {
      e.cvv = "请输入 3-4 位 CVV";
    }
    if (!form.cardholder_name.trim()) {
      e.cardholder_name = "持卡人姓名不能为空";
    }
    if (!form.billing_zip.trim()) {
      e.billing_zip = "账单邮编不能为空";
    }
    if (!form.billing_country.trim() || form.billing_country.length !== 2) {
      e.billing_country = "国家代码 2 位（如 US、CN）";
    }
    setErrors(e);
    return Object.keys(e).length === 0;
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!validate()) return;
    createMutation.mutate({
      card_number: form.card_number,
      expiry_month: parseInt(form.expiry_month),
      expiry_year: parseInt(form.expiry_year),
      cvv: form.cvv,
      cardholder_name: form.cardholder_name,
      billing_zip: form.billing_zip,
      billing_country: form.billing_country.toUpperCase(),
    });
  };

  const inputClass = (field: string) =>
    cn(
      "w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none transition-colors focus:border-primary",
      errors[field] ? "border-red-500" : "focus:bg-accent/50"
    );

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-xl border border-border bg-card shadow-xl">
        <div className="flex items-center justify-between border-b border-border px-6 py-4">
          <h2 className="text-lg font-semibold">新增信用卡</h2>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
          >
            <XCircle className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-6">
          {serverError && (
            <div className="rounded-lg bg-red-500/10 border border-red-500/20 px-4 py-2.5 text-sm text-red-500">
              {serverError}
            </div>
          )}

          <div>
            <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
              卡号
            </label>
            <input
              className={inputClass("card_number")}
              placeholder="4111 1111 1111 1111"
              value={form.card_number}
              onChange={(e) =>
                setForm((f) => ({ ...f, card_number: e.target.value }))
              }
            />
            {errors.card_number && (
              <p className="mt-1 text-xs text-red-500">{errors.card_number}</p>
            )}
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                有效期月
              </label>
              <input
                className={inputClass("expiry_month")}
                placeholder="MM"
                type="number"
                min="1"
                max="12"
                value={form.expiry_month}
                onChange={(e) =>
                  setForm((f) => ({ ...f, expiry_month: e.target.value }))
                }
              />
              {errors.expiry_month && (
                <p className="mt-1 text-xs text-red-500">{errors.expiry_month}</p>
              )}
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                有效期年
              </label>
              <input
                className={inputClass("expiry_year")}
                placeholder="YYYY"
                type="number"
                value={form.expiry_year}
                onChange={(e) =>
                  setForm((f) => ({ ...f, expiry_year: e.target.value }))
                }
              />
              {errors.expiry_year && (
                <p className="mt-1 text-xs text-red-500">{errors.expiry_year}</p>
              )}
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                CVV
              </label>
              <input
                className={inputClass("cvv")}
                placeholder="123"
                type="password"
                maxLength={4}
                value={form.cvv}
                onChange={(e) =>
                  setForm((f) => ({ ...f, cvv: e.target.value }))
                }
              />
              {errors.cvv && (
                <p className="mt-1 text-xs text-red-500">{errors.cvv}</p>
              )}
            </div>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
              持卡人姓名
            </label>
            <input
              className={inputClass("cardholder_name")}
              placeholder="John Doe"
              value={form.cardholder_name}
              onChange={(e) =>
                setForm((f) => ({ ...f, cardholder_name: e.target.value }))
              }
            />
            {errors.cardholder_name && (
              <p className="mt-1 text-xs text-red-500">{errors.cardholder_name}</p>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                账单邮编
              </label>
              <input
                className={inputClass("billing_zip")}
                placeholder="10001"
                value={form.billing_zip}
                onChange={(e) =>
                  setForm((f) => ({ ...f, billing_zip: e.target.value }))
                }
              />
              {errors.billing_zip && (
                <p className="mt-1 text-xs text-red-500">{errors.billing_zip}</p>
              )}
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                国家代码
              </label>
              <input
                className={inputClass("billing_country")}
                placeholder="US"
                maxLength={2}
                value={form.billing_country}
                onChange={(e) =>
                  setForm((f) => ({
                    ...f,
                    billing_country: e.target.value.toUpperCase(),
                  }))
                }
              />
              {errors.billing_country && (
                <p className="mt-1 text-xs text-red-500">
                  {errors.billing_country}
                </p>
              )}
            </div>
          </div>

          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-border bg-card px-4 py-2 text-sm font-medium transition-colors hover:bg-accent"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground shadow-sm transition-colors hover:bg-primary/90 disabled:opacity-50"
            >
              {createMutation.isPending && (
                <Loader2 className="h-4 w-4 animate-spin" />
              )}
              {createMutation.isPending ? "创建中..." : "确认导入"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
