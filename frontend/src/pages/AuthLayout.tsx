import type { ReactNode } from "react";
import { Logo } from "../components/ui";

export default function AuthLayout({ title, children, footer }: { title: string; children: ReactNode; footer: ReactNode }) {
  return (
    <div className="flex min-h-full flex-col items-center justify-center bg-canvas px-4 py-16">
      <div className="w-full max-w-[440px]">
        <Logo className="mb-10" />
        <h1 className="mb-8 font-display text-[40px] leading-none font-normal tracking-[-0.8px]">{title}</h1>
        {children}
        <p className="mt-8 text-sm text-muted">{footer}</p>
      </div>
    </div>
  );
}
