"use client";

import { useRouter } from "next/navigation";
import { RequestForm } from "@/components/RequestForm";
import { Shell } from "@/components/Shell";
import { Card } from "@/components/ui";
import { api } from "@/lib/api";
import type { RequestOut } from "@/lib/types";

export default function NewRequest() {
  const router = useRouter();
  return (
    <Shell>
      {(user) =>
        user.role !== "requester" ? (
          <p>Only a requester can create a request.</p>
        ) : (
          <Card title="New purchase request">
            <RequestForm
              submitLabel="Create request"
              onSubmit={async (body) => {
                const made = await api<RequestOut>("/requests", {
                  method: "POST",
                  body: JSON.stringify(body),
                });
                router.push(`/requests/${made.id}`);
              }}
            />
          </Card>
        )
      }
    </Shell>
  );
}
