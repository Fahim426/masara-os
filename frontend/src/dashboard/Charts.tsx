import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { amount } from "../data";

export function FinanceChart({
  data,
}: {
  data: { month: string; revenue: string; expenses: string }[];
}) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart
        data={data.map((t) => ({
          ...t,
          revenue: Number(t.revenue),
          expenses: Number(t.expenses),
        }))}
        margin={{ top: 8, right: 10, bottom: 0, left: -12 }}
      >
        <defs>
          <linearGradient id="rev" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--chart-1)" stopOpacity={0.24} />
            <stop offset="100%" stopColor="var(--chart-1)" stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} stroke="var(--line)" />
        <XAxis
          dataKey="month"
          axisLine={false}
          tickLine={false}
          tick={{ fill: "var(--muted)", fontSize: 12 }}
        />
        <YAxis
          axisLine={false}
          tickLine={false}
          width={44}
          tick={{ fill: "var(--muted)", fontSize: 12 }}
          tickFormatter={(n) => n / 1000 + "K"}
        />
        <Tooltip
          formatter={(v) => "AED " + amount(Number(v))}
          contentStyle={{
            background: "var(--card)",
            border: "1px solid var(--line)",
            borderRadius: 10,
            color: "var(--ink)",
          }}
        />
        <Area
          dataKey="revenue"
          name="Revenue (demo)"
          type="monotone"
          stroke="var(--chart-1)"
          strokeWidth={2.5}
          fill="url(#rev)"
          isAnimationActive={false}
          activeDot={{ r: 4 }}
        />
        <Area
          dataKey="expenses"
          name="Expenses (demo)"
          type="monotone"
          stroke="var(--brass)"
          strokeWidth={2}
          strokeDasharray="5 4"
          fill="none"
          isAnimationActive={false}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export const donutColors = [
  "var(--forest-700)",
  "var(--brass)",
  "var(--sage)",
  "#5f8f78",
  "var(--sand)",
  "#7a5420",
];

export function Donut({
  data,
}: {
  data: { name: string; count: number }[];
}) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <PieChart>
        <Pie
          data={data}
          dataKey="count"
          nameKey="name"
          innerRadius="64%"
          outerRadius="96%"
          paddingAngle={2}
          stroke="none"
          isAnimationActive={false}
        >
          {data.map((d, i) => (
            <Cell key={d.name} fill={donutColors[i % donutColors.length]} />
          ))}
        </Pie>
        <Tooltip
          formatter={(v) => v + " leads"}
          contentStyle={{
            background: "var(--card)",
            border: "1px solid var(--line)",
            borderRadius: 10,
            color: "var(--ink)",
          }}
        />
      </PieChart>
    </ResponsiveContainer>
  );
}
