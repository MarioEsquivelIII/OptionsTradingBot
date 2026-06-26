"use client";

import { useQuery } from "@tanstack/react-query";
import { apiGet } from "@/lib/api";
import { PageTitle, Card } from "@/components/ui";

export default function AuditPage() {
  const { data, isLoading } = useQuery({ queryKey: ["audit"], queryFn: () => apiGet("/api/v1/audit") });

  return (
    <div>
      <PageTitle
        title="Audit Log"
        subtitle="Immutable, append-only, hash-chained. Secrets are never recorded."
      />
      <Card>
        {isLoading ? (
          <p className="text-muted">Loading…</p>
        ) : data?.items?.length ? (
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Event</th>
                <th>Action</th>
                <th>Severity</th>
                <th>Entity</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((a: any) => (
                <tr key={a.id}>
                  <td className="text-muted">{new Date(a.created_at).toLocaleString()}</td>
                  <td>{a.event_type}</td>
                  <td>{a.action}</td>
                  <td>{a.severity}</td>
                  <td className="text-muted">
                    {a.entity_type}
                    {a.entity_id ? `:${a.entity_id.slice(0, 8)}` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="py-6 text-center text-muted">No audit entries.</p>
        )}
      </Card>
    </div>
  );
}
