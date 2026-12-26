import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { get } from "../services/api";
import { entries, periodParams } from "../utils";
import { Period, Section, QueryState, Empty } from "../components/Common";
import { Trend, Donut, Bars, Rates } from "./Dashboard";
export function Analytics() {
  const [period, setPeriod] = useState("All time"),
    params = periodParams(period);
  const summary = useQuery({
      queryKey: ["analytics", "summary", params],
      queryFn: () => get("/analytics/summary", params),
    }),
    roles = useQuery({
      queryKey: ["analytics", "roles", params],
      queryFn: () => get("/analytics/role-distribution", params),
    });
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Analytics</h1>
          <p>Understand your application journey and conversion trends.</p>
        </div>
        <Period value={period} onChange={setPeriod} />
      </div>
      <QueryState query={summary}>
        {(d) => {
          const trends = entries(d.by_date),
            monthly = {};
          for (const r of trends) {
            const month = r.name.slice(0, 7);
            monthly[month] = (monthly[month] || 0) + r.value;
          }
          return (
            <>
              <div className="grid-main">
                <Section title="Application trends">
                  <Trend data={trends} />
                </Section>
                <Section title="Status distribution">
                  <Donut data={entries(d.by_status)} />
                </Section>
              </div>
              <div className="grid-main equal">
                <Section title="Role distribution">
                  <QueryState query={roles}>
                    {(rows) => <Bars data={rows} />}
                  </QueryState>
                </Section>
                <Section title="Location distribution">
                  <Bars data={entries(d.by_location)} />
                </Section>
                <Section title="Monthly activity">
                  <Bars data={entries(monthly)} />
                </Section>
                <Section title="Application funnel">
                  <div className="funnel">
                    {[
                      ["Applications", d.total_applications],
                      ["Shortlisted", d.total_shortlisted],
                      ["In interview", d.total_interviews],
                      ["Offers", d.total_offers],
                    ].map(([name, value]) => (
                      <div key={name}>
                        <span>{name}</span>
                        <div>
                          <i
                            style={{
                              width:
                                Math.max(
                                  0,
                                  d.total_applications
                                    ? (100 * value) / d.total_applications
                                    : 0,
                                ) + "%",
                            }}
                          />
                        </div>
                        <strong>{value}</strong>
                      </div>
                    ))}
                  </div>
                  <small className="muted">Current pipeline stages</small>
                </Section>
                <Section title="Conversion rates">
                  <Rates data={d} />
                </Section>
                <Section title="Compensation insights">
                  {d.stipends?.length ? (
                    d.stipends.map((s) => (
                      <div className="comp-row" key={s.currency}>
                        <span>{s.currency || "Currency not recorded"}</span>
                        <p>
                          Average{" "}
                          <strong>
                            {Number(s.average_stipend).toLocaleString("en-IN")}
                          </strong>
                        </p>
                        <p>
                          Highest{" "}
                          <strong>
                            {Number(s.highest_stipend).toLocaleString("en-IN")}
                          </strong>
                        </p>
                        <small>{s.highest_companies.join(", ")}</small>
                      </div>
                    ))
                  ) : (
                    <Empty
                      title="No stipend information"
                      description="Add compensation details to see insights."
                    />
                  )}
                </Section>
              </div>
            </>
          );
        }}
      </QueryState>
    </>
  );
}
