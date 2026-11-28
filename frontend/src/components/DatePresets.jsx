// Date presets + custom range. Presets are resolved by the backend in the browser's time zone,
// so "Today" means the local calendar day, not the UTC day.
import { Input, Select } from "./ui";

export const PRESET_OPTIONS = [
  { value: "", label: "All time" },
  { value: "today", label: "Today" },
  { value: "last_7_days", label: "Last 7 days" },
  { value: "last_30_days", label: "Last 30 days" },
  { value: "last_90_days", label: "Last 90 days" },
  { value: "this_month", label: "This month" },
  { value: "previous_month", label: "Previous month" },
  { value: "custom", label: "Custom range" },
];

/** Converts the picker state to API params: {preset} or {start, end} or {}. */
export function rangeParams(r) {
  if (r.preset && r.preset !== "custom") return { preset: r.preset };
  if (r.preset === "custom") return { start: r.start, end: r.end };
  return {};
}

export const EMPTY_RANGE = { preset: "", start: "", end: "" };

export default function DatePresets({ value, onChange }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Select
        aria-label="Date range"
        className="h-9 w-44"
        placeholder="All time"
        options={PRESET_OPTIONS.slice(1)}
        value={value.preset}
        onChange={(e) => onChange({ ...value, preset: e.target.value })}
      />
      {value.preset === "custom" && (
        <>
          <Input type="date" aria-label="Start date" className="h-9 w-[150px]" value={value.start} max={value.end || undefined}
            onChange={(e) => onChange({ ...value, start: e.target.value })} />
          <span className="text-xs text-muted">to</span>
          <Input type="date" aria-label="End date" className="h-9 w-[150px]" value={value.end} min={value.start || undefined}
            onChange={(e) => onChange({ ...value, end: e.target.value })} />
        </>
      )}
    </div>
  );
}
