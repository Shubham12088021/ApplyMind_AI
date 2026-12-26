import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  BriefcaseBusiness,
  Clock,
  CheckCircle2,
  CalendarDays,
  Trophy,
  XCircle,
  ArrowUpRight,
  Plus,
  Sparkles,
  Bell,
  ChartNoAxesCombined,
} from "lucide-react";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  PieChart,
  Pie,
  Cell,
  Legend,
  BarChart,
  Bar,
} from "recharts";
import { useAuth } from "../context/Auth";
import { get } from "../services/api";
import { entries, periodParams, dateLabel, money } from "../utils";
import {
  Badge,
  Empty,
  Section,
  QueryState,
  Period,
} from "../components/Common";
const palette = [
  "#087f70",
  "#79b8a7",
  "#e8ab59",
  "#6489c1",
  "#a7c875",
  "#d88179",
  "#a28cb9",
];
const metrics = [
  ["Total applications", "total_applications", BriefcaseBusiness, "violet"],
  ["Pending", "total_pending", Clock, "amber"],
  ["Shortlisted", "total_shortlisted", CheckCircle2, "blue"],
  ["Interviews", "total_interviews", CalendarDays, "purple"],
  ["Offers", "total_offers", Trophy, "green"],
  ["Rejections", "total_rejections", XCircle, "red"],
];
export function Trend({ data }) {
  return data.length ? (
    <div className="chart">
      <ResponsiveContainer width="100%" height={235}>
        <AreaChart data={data}>
          <defs>
            <linearGradient id="activity-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#16a18a" stopOpacity={.28} />
              <stop offset="100%" stopColor="#16a18a" stopOpacity={.02} />
            </linearGradient>
          </defs>
          <CartesianGrid
            strokeDasharray="3 3"
            vertical={false}
            stroke="var(--border)"
          />
          <XAxis
            dataKey="name"
            tick={{ fontSize: 11, fill: "var(--muted)" }}
            tickFormatter={(s) => s.slice(5)}
            axisLine={false}
          />
          <YAxis
            allowDecimals={false}
            tick={{ fontSize: 11, fill: "var(--muted)" }}
            axisLine={false}
          />
          <Tooltip />
          <Area
            isAnimationActive={false}
            type="monotone"
            dataKey="value"
            name="Applications"
            stroke="var(--accent)"
            fill="url(#activity-fill)"
            strokeWidth={2.5}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  ) : (
    <Empty
      title="No activity in this period"
      description="Add an application to start tracking activity."
    />
  );
}
export function Donut({ data }) {
  return data.length ? (
    <div className="chart">
      <ResponsiveContainer width="100%" height={235}>
        <PieChart>
          <Pie
            isAnimationActive={false}
            data={data}
            dataKey="value"
            nameKey="name"
            innerRadius={56}
            outerRadius={83}
            paddingAngle={4}
          >
            {data.map((r, i) => (
              <Cell key={r.name} fill={palette[i % palette.length]} />
            ))}
          </Pie>
          <Tooltip />
          <Legend iconType="circle" wrapperStyle={{ fontSize: 11 }} formatter={(value) => <span style={{ color: "var(--muted)" }}>{value}</span>} />
        </PieChart>
      </ResponsiveContainer>
    </div>
  ) : (
    <Empty
      title="No status data"
      description="Your application stages appear here."
    />
  );
}
export function Bars({ data }) {
  return data.length ? (
    <div className="chart">
      <ResponsiveContainer width="100%" height={240}>
        <BarChart
          data={data}
          layout="vertical"
          margin={{ left: 10, right: 15 }}
        >
          <CartesianGrid
            stroke="var(--border)"
            horizontal={false}
            strokeDasharray="3 3"
          />
          <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: "var(--muted)" }} />
          <YAxis
            dataKey="name"
            type="category"
            width={105}
            tick={{ fontSize: 11, fill: "var(--muted)" }}
          />
          <Tooltip />
          <Bar
            isAnimationActive={false}
            dataKey="value"
            name="Applications"
            fill="var(--accent)"
            radius={[0, 5, 5, 0]}
          />
        </BarChart>
      </ResponsiveContainer>
    </div>
  ) : (
    <Empty title="No data for this period" />
  );
}
export function Rates({ data }) {
  return (
    <div className="rates">
      {[
        ["Response rate", data.response_rate],
        ["Interview conversion", data.interview_conversion_rate],
        ["Offer conversion", data.offer_conversion_rate],
      ].map(([name, value]) => (
        <div key={name}>
          <div className="rate-label">
            <span>{name}</span>
            <strong>{value ?? 0}%</strong>
          </div>
          <div className="progress">
            <i style={{ width: (value ?? 0) + "%" }} />
          </div>
        </div>
      ))}
    </div>
  );
}
export function Recent({ apps }) {
  return apps.length ? (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Company / Role</th>
            <th>Date applied</th>
            <th>Compensation</th>
            <th>Status</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {apps.map((a) => (
            <tr key={a.id}>
              <td>
                <Link className="company-cell" to={"/applications/" + a.id}>
                  <span className="company-icon">
                    {a.company_name.slice(0, 1)}
                  </span>
                  <span>
                    <strong>{a.company_name}</strong>
                    <small>{a.job_role || "Role not provided"}</small>
                  </span>
                </Link>
              </td>
              <td>{dateLabel(a.applied_date)}</td>
              <td>{money(a)}</td>
              <td>
                <Badge status={a.application_status} />
              </td>
              <td>
                <Link
                  aria-label={"View " + a.company_name}
                  to={"/applications/" + a.id}
                >
                  <ArrowUpRight size={17} />
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ) : (
    <Empty
      title="Your next opportunity starts here"
      description="Add your first application to see it on your dashboard."
      action={
        <Link className="primary button" to="/applications?new=1">
          <Plus size={16} /> Add application
        </Link>
      }
    />
  );
}
export function Dashboard() {
  const { user } = useAuth(),
    [period, setPeriod] = useState("All time"),
    params = periodParams(period);
  const report = useQuery({
    queryKey: ["analytics", "dashboard", params],
    queryFn: () => get("/analytics/dashboard", params),
  });
  const apps = useQuery({
    queryKey: ["applications", "recent", params],
    queryFn: () => get("/applications", { ...params, page_size: 5 }),
  });
  const reminders = useQuery({
    queryKey: ["reminders"],
    queryFn: () => get("/reminders"),
  });
  return (
    <>
      <div className="page-heading dashboard-heading">
        <div>
          <h1>Welcome back, {user.name.split(" ")[0]}</h1>
          <p>Here's how your job search is progressing.</p>
        </div>
        <Period value={period} onChange={setPeriod} />
      </div>
      <section className="dashboard-hero" aria-label="Quick application entry">
        <div className="hero-copy">
          <span className="hero-kicker"><Sparkles size={16} /> AI-powered application tracking</span>
          <h2>Your next opportunity<br /> starts with a sentence.</h2>
          <p>Tell ApplyMind where you applied. It organizes the details, so you can focus on your next move.</p>
          <div className="hero-actions">
            <Link className="hero-action hero-primary" to="/applications?new=1"><Plus size={18} /> Log an application</Link>
            <Link className="hero-action hero-secondary" to="/chat"><Sparkles size={17} /> Ask AI <ArrowUpRight size={15} /></Link>
          </div>
        </div>
        <div className="hero-visual" aria-hidden="true">
          <div className="hero-orbit hero-orbit-outer" />
          <div className="hero-orbit hero-orbit-inner" />
          <div className="hero-emblem"><Sparkles size={72} strokeWidth={1.5} /></div>
          <span className="hero-satellite satellite-one"><BriefcaseBusiness size={24} /></span>
          <span className="hero-satellite satellite-two"><CheckCircle2 size={23} /></span>
          <span className="hero-satellite satellite-three"><ChartNoAxesCombined size={23} /></span>
        </div>
      </section>
      <QueryState query={report}>
        {(d) => (
          <>
            <div className="metric-grid">
              {metrics.map(([label, key, Icon, color]) => (
                <div className="metric" key={key}>
                  <span className={"metric-icon " + color}>
                    <Icon size={20} />
                  </span>
                  <strong>{d[key]}</strong>
                  <p>{label}</p>
                  <small>{period === "All time" ? "All time" : period}</small>
                </div>
              ))}
            </div>
            <div className="grid-main">
              <Section
                title="Application activity"
                subtitle="Track your progress over time"
              >
                <Trend data={entries(d.by_date)} />
              </Section>
              <Section
                title="Status breakdown"
                subtitle="Your application pipeline"
              >
                <Donut data={entries(d.by_status)} />
              </Section>
            </div>
            <div className="grid-main">
              <Section
                title="Conversion rates"
                subtitle="Performance of your application journey"
              >
                <Rates data={d} />
              </Section>
              <Section title="Quick actions">
                <div className="quick-grid">
                  {[
                    ["Add application", "/applications?new=1", Plus],
                    ["Ask AI", "/chat", Sparkles],
                    ["Add reminder", "/reminders?new=1", Bell],
                    ["View analytics", "/analytics", ChartNoAxesCombined],
                  ].map(([t, to, Icon]) => (
                    <Link key={t} to={to}>
                      <Icon size={20} />
                      <span>{t}</span>
                      <ArrowUpRight size={15} />
                    </Link>
                  ))}
                </div>
              </Section>
            </div>
          </>
        )}
      </QueryState>
      <div className="grid-main recent-grid">
        <Section
          title="Recent applications"
          action={
            <Link className="text-link" to="/applications">
              View all <ArrowUpRight size={14} />
            </Link>
          }
        >
          <QueryState query={apps}>
            {(data) => <Recent apps={data} />}
          </QueryState>
        </Section>
        <Section
          title="Upcoming & pending"
          action={
            <Link className="text-link" to="/reminders">
              View all
            </Link>
          }
        >
          <QueryState query={reminders}>
            {(data) =>
              data.some((r) => !r.completed) ? (
                <div className="reminder-preview">
                  {data
                    .filter((r) => !r.completed)
                    .slice(0, 5)
                    .map((r) => (
                      <Link to="/reminders" key={r.id}>
                        <span className="metric-icon purple">
                          <CalendarDays size={17} />
                        </span>
                        <div>
                          <strong>{r.reminder_type}</strong>
                          <small>{dateLabel(r.reminder_date)}</small>
                        </div>
                      </Link>
                    ))}
                </div>
              ) : (
                <Empty
                  title="You're all caught up"
                  description="Upcoming interviews, assessments and reminders will appear here."
                />
              )
            }
          </QueryState>
        </Section>
      </div>
    </>
  );
}
