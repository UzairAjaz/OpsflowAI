import type { LucideIcon } from "lucide-react";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";

type PlaceholderPageProps = {
  title: string;
  description: string;
  icon: LucideIcon;
  message: string;
};

export function PlaceholderPage({
  title,
  description,
  icon,
  message,
}: PlaceholderPageProps) {
  return (
    <div className="space-y-6">
      <PageHeader title={title} description={description} />
      <Card className="p-5">
        <EmptyState
          icon={icon}
          title="This workspace is next"
          description={message}
          action={<Badge variant="outline">Coming in Step 3</Badge>}
        />
      </Card>
    </div>
  );
}
