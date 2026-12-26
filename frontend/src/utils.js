import { format, subDays, startOfMonth } from "date-fns";
export const statuses = [
  "Applied",
  "Under Review",
  "Shortlisted",
  "OA Scheduled",
  "OA Completed",
  "Interview Scheduled",
  "Interview Completed",
  "HR Round",
  "Selected",
  "Offered",
  "Rejected",
  "Withdrawn",
  "No Response",
];
export const today = () =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
export const dateLabel = (d) =>
  d
    ? format(new Date(d.slice(0, 10) + "T00:00:00"), "MMM d, yyyy")
    : "Not provided";
export const money = (a) =>
  a.stipend != null
    ? (a.currency || "") +
      " " +
      Number(a.stipend).toLocaleString("en-IN") +
      "/mo"
    : a.salary_lpa != null
      ? Number(a.salary_lpa) + " LPA"
      : "—";
export const periodParams = (period) => {
  const end = today(),
    date = new Date(end + "T00:00:00");
  return period === "All time"
    ? {}
    : {
        date_from: format(
          period === "This month"
            ? startOfMonth(date)
            : subDays(date, period === "Last 7 days" ? 6 : 29),
          "yyyy-MM-dd",
        ),
        date_to: end,
      };
};
export const entries = (obj) =>
  Object.entries(obj || {}).map(([name, value]) => ({ name, value }));
export const groups = [
  ["Applied", ["Applied", "Under Review", "No Response"]],
  ["Shortlisted", ["Shortlisted"]],
  ["Assessment", ["OA Scheduled", "OA Completed"]],
  ["Interview", ["Interview Scheduled", "Interview Completed", "HR Round"]],
  ["Offered", ["Selected", "Offered"]],
  ["Rejected", ["Rejected", "Withdrawn"]],
];
export const groupTarget = (g) =>
  ({ Assessment: "OA Scheduled", Interview: "Interview Scheduled" })[g] || g;
