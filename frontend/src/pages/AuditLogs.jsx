import AuditTable from "../components/AuditTable";
import { PageHeader } from "../components/ui";

export default function AuditLogs() {
  return (
    <>
      <PageHeader title="Audit Logs" description="Append-only history of important activity in your account. Passwords, tokens and financial inputs are never logged. Select a row for details." />
      <AuditTable endpoint="/audit-logs" />
    </>
  );
}
