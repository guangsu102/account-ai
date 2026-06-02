import { useEffect, type ReactNode } from "react";
import { useThemeStore } from "@/stores/themeStore";

export function ThemeSync({ children }: { children: ReactNode }) {
  const theme = useThemeStore((s) => s.theme);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    document.documentElement.style.colorScheme = theme;
  }, [theme]);
  return <>{children}</>;
}
