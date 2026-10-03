import { Badge } from "@/components/ui/badge";
import { CLIENT_STATUS_LABELS, type ClientStatus } from "@/lib/submittals";

const STATUS_VARIANT: Partial<Record<ClientStatus, "default" | "secondary" | "destructive" | "outline">> = {
  pending_approval: "default",
  rejected: "destructive",
  withdrawn: "outline",
};

export function StatusChip({ status }: { status: ClientStatus }) {
  return <Badge variant={STATUS_VARIANT[status] ?? "secondary"}>{CLIENT_STATUS_LABELS[status]}</Badge>;
}
