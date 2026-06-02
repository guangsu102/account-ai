import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { assetApi } from "@/api/asset";
import { cn } from "@/lib/utils";
import { XCircle, Loader2 } from "lucide-react";

interface EmailFormModalProps {
  open: boolean;
  onClose: () => void;
  onSuccess: () => void;
}

export function EmailFormModal({ open, onClose, onSuccess }: EmailFormModalProps) {
  const [form, setForm] = useState({
    email: "",
    password: "",
    imap_host: "",
    imap_port: "993",
    platform_key: "",
    proxy_url: "",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState("");

  const createMutation = useMutation({
    mutationFn: assetApi.createEmail,
    onSuccess: () => {
      onSuccess();
      onClose();
      setForm({
        email: "",
        password: "",
        imap_host: "",
        imap_port: "993",
        platform_key: "",
        proxy_url: "",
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
    if (!form.email.includes("@")) {
      e.email = "请输入有效的邮箱地址";
    }
    if (!form.password.trim()) {
      e.password = "密码不能为空";
    }
    if (!form.imap_host.trim()) {
      e.imap_host = "IMAP 服务器地址不能为空";
    }
    const port = parseInt(form.imap_port);
    if (!port || port < 1 || port > 65535) {
      e.imap_port = "端口号 1-65535";
    }
    setErrors(e);
    return Object.keys(e).length === 0;
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!validate()) return;
    createMutation.mutate({
      email: form.email,
      password: form.password,
      imap_host: form.imap_host,
      imap_port: parseInt(form.imap_port),
      platform_key: form.platform_key || null,
      proxy_url: form.proxy_url || null,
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
          <h2 className="text-lg font-semibold">新增邮箱资产</h2>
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
              邮箱地址
            </label>
            <input
              className={inputClass("email")}
              type="email"
              placeholder="register@example.com"
              value={form.email}
              onChange={(e) =>
                setForm((f) => ({ ...f, email: e.target.value }))
              }
            />
            {errors.email && (
              <p className="mt-1 text-xs text-red-500">{errors.email}</p>
            )}
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
              邮箱密码（IMAP 登录密码）
            </label>
            <input
              className={inputClass("password")}
              type="password"
              placeholder="••••••••"
              value={form.password}
              onChange={(e) =>
                setForm((f) => ({ ...f, password: e.target.value }))
              }
            />
            {errors.password && (
              <p className="mt-1 text-xs text-red-500">{errors.password}</p>
            )}
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div className="col-span-2">
              <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                IMAP 服务器
              </label>
              <input
                className={inputClass("imap_host")}
                placeholder="imap.example.com"
                value={form.imap_host}
                onChange={(e) =>
                  setForm((f) => ({ ...f, imap_host: e.target.value }))
                }
              />
              {errors.imap_host && (
                <p className="mt-1 text-xs text-red-500">{errors.imap_host}</p>
              )}
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                端口
              </label>
              <input
                className={inputClass("imap_port")}
                type="number"
                min="1"
                max="65535"
                placeholder="993"
                value={form.imap_port}
                onChange={(e) =>
                  setForm((f) => ({ ...f, imap_port: e.target.value }))
                }
              />
              {errors.imap_port && (
                <p className="mt-1 text-xs text-red-500">{errors.imap_port}</p>
              )}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                限定平台
              </label>
              <select
                className={inputClass("platform_key")}
                value={form.platform_key}
                onChange={(e) =>
                  setForm((f) => ({ ...f, platform_key: e.target.value }))
                }
              >
                <option value="">通用（不限定）</option>
                <option value="cursor">Cursor</option>
                <option value="windsurf">Windsurf</option>
              </select>
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
                代理 URL（可选）
              </label>
              <input
                className={inputClass("proxy_url")}
                placeholder="http://user:pass@host:port"
                value={form.proxy_url}
                onChange={(e) =>
                  setForm((f) => ({ ...f, proxy_url: e.target.value }))
                }
              />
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
              {createMutation.isPending ? "创建中..." : "确认添加"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
