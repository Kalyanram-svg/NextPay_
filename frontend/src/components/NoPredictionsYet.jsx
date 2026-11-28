// v1.2 empty state for accounts with no prediction records at all (no fake charts, no 0% figures).
import { BarChart3 } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useApi } from "../hooks/useApi";
import { Button, Card, EmptyState } from "./ui";

/** true / false once known, null while loading or if the check failed. */
export function useHasPredictions() {
  const { data } = useApi("/predictions", { page_size: 1 });
  return data ? data.total > 0 : null;
}

export default function NoPredictionsYet() {
  const navigate = useNavigate();
  return (
    <Card data-testid="no-predictions">
      <EmptyState icon={BarChart3} title="No prediction data available yet."
        description="Once customer risk assessments are completed, your prediction statistics and analytics will appear here."
        action={<Button onClick={() => navigate("/risk-assessment")}>Go to Risk Assessment</Button>} />
    </Card>
  );
}
