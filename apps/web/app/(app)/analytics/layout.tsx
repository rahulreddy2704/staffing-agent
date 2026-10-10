import type { ReactNode } from "react";

import { RecruitingGate } from "@/components/recruiting-gate";

export default function Layout({ children }: { children: ReactNode }) {
  return <RecruitingGate>{children}</RecruitingGate>;
}
