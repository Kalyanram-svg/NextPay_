import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CHART, RISK_COLORS } from "../utils/format";

// Colours are CSS variables, so every chart follows the light/dark theme.
export const axis = { stroke: CHART.muted, tick: { fill: CHART.muted }, fontSize: 12, tickLine: false, axisLine: false };
export const tooltipStyle = {
  contentStyle: { borderRadius: 10, border: `1px solid ${CHART.grid}`, fontSize: 12, background: CHART.card, color: CHART.ink },
  labelStyle: { color: CHART.ink }, itemStyle: { color: CHART.ink },
};
export const legendStyle = { wrapperStyle: { fontSize: 12, color: CHART.muted }, iconType: "circle", iconSize: 8 };

export function RiskBars({ risk, height = 220 }) {
  const data = ["Low", "Medium", "High"].map((k) => ({ name: k, value: risk?.[k] || 0 }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke={CHART.grid} />
        <XAxis dataKey="name" {...axis} />
        <YAxis allowDecimals={false} {...axis} />
        <Tooltip {...tooltipStyle} cursor={{ fill: CHART.cursor }} />
        <Bar dataKey="value" name="Customers" radius={[6, 6, 0, 0]} maxBarSize={56}>
          {data.map((d) => <Cell key={d.name} fill={RISK_COLORS[d.name]} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function SimpleBars({ data, x, bars, height = 240, layout = "horizontal", yFormatter, xFormatter, tipFormatter, labelWidth = 150 }) {
  const tip = tipFormatter || yFormatter;
  const vertical = layout === "vertical";
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout={layout} margin={{ top: 8, right: 12, left: vertical ? 8 : -12, bottom: 0 }}>
        <CartesianGrid vertical={vertical} horizontal={!vertical} stroke={CHART.grid} />
        {vertical ? (
          <>
            <XAxis type="number" {...axis} tickFormatter={xFormatter} />
            <YAxis type="category" dataKey={x} width={labelWidth} {...axis} />
          </>
        ) : (
          <>
            <XAxis dataKey={x} {...axis} />
            <YAxis allowDecimals={false} {...axis} tickFormatter={yFormatter} />
          </>
        )}
        <Tooltip {...tooltipStyle} cursor={{ fill: CHART.cursor }} formatter={tip ? (v) => tip(v) : undefined} />
        {bars.length > 1 && <Legend {...legendStyle} />}
        {bars.map((b) => (
          <Bar key={b.key} dataKey={b.key} name={b.name} fill={b.color || CHART.primary} radius={vertical ? [0, 6, 6, 0] : [6, 6, 0, 0]} maxBarSize={40} stackId={b.stack} />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

export function TrendLine({ data, lines, x = "date", height = 240, yFormatter }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke={CHART.grid} />
        <XAxis dataKey={x} {...axis} />
        <YAxis {...axis} tickFormatter={yFormatter} />
        <Tooltip {...tooltipStyle} formatter={yFormatter ? (v) => yFormatter(v) : undefined} />
        {lines.length > 1 && <Legend {...legendStyle} />}
        {lines.map((l) => (
          <Line key={l.key} dataKey={l.key} name={l.name} stroke={l.color || CHART.primary} strokeWidth={2} dot={{ r: 2.5 }} type="monotone" />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}
