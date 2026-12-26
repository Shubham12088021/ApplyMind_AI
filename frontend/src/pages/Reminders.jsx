import { useState, useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import {
  addDays,
  addMonths,
  startOfMonth,
  endOfMonth,
  startOfWeek,
  endOfWeek,
  eachDayOfInterval,
  format,
  isSameMonth,
} from "date-fns";
import {
  CalendarDays,
  Plus,
  Check,
  Trash2,
  Pencil,
  ChevronLeft,
  ChevronRight,
  Clock,
} from "lucide-react";
import toast from "react-hot-toast";
import { get, post, patch, remove, errorText } from "../services/api";
import {
  QueryState,
  Section,
  Dialog,
  Button,
  Empty,
} from "../components/Common";
import { dateLabel, today } from "../utils";
const types = [
  "Interview",
  "Technical interview",
  "HR interview",
  "Online assessment",
  "Application deadline",
  "Follow-up",
];
function ReminderForm({ item, date, onClose }) {
  const qc = useQueryClient(),
    [data, setData] = useState({
      application_id: item?.application_id || "",
      reminder_type: item?.reminder_type || "Interview",
      reminder_date: item?.reminder_date || date || today(),
      description: item?.description || "",
    }),
    [busy, setBusy] = useState(false);
  const apps = useQuery({
    queryKey: ["applications", "all"],
    queryFn: async () => {
      let all = [],
        batch,
        page = 1;
      do {
        batch = await get("/applications", { page: page++, page_size: 200 });
        all.push(...batch);
      } while (batch.length === 200);
      return all;
    },
  });
  const set = (k, v) => setData({ ...data, [k]: v });
  return (
    <Dialog title={item ? "Edit reminder" : "Add reminder"} onClose={onClose}>
      <form
        className="dialog-body"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            const body = {
              ...data,
              application_id: Number(data.application_id),
              description: data.description || null,
            };
            if (item) {
              delete body.application_id;
              await patch("/reminders/" + item.id, body);
            } else await post("/reminders", body);
            qc.invalidateQueries();
            toast.success("Reminder saved");
            onClose();
          } catch (err) {
            toast.error(errorText(err));
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Application
          <QueryState query={apps}>
            {(rows) => (
              <select
                aria-label="Application"
                required
                disabled={!!item}
                value={data.application_id}
                onChange={(e) => set("application_id", e.target.value)}
              >
                <option value="">Select application</option>
                {rows.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.company_name} · {a.job_role || "Application"}
                  </option>
                ))}
              </select>
            )}
          </QueryState>
        </label>
        <label>
          Type
          <select
            value={data.reminder_type}
            onChange={(e) => set("reminder_type", e.target.value)}
          >
            {[...new Set([...types, data.reminder_type])].map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        </label>
        <label>
          Date
          <input
            type="date"
            required
            value={data.reminder_date}
            onChange={(e) => set("reminder_date", e.target.value)}
          />
        </label>
        <label>
          Description
          <textarea
            rows={3}
            value={data.description}
            onChange={(e) => set("description", e.target.value)}
          />
        </label>
        <div className="dialog-actions">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <Button className="primary" busy={busy}>
            Save reminder
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
const typeColor = (t) =>
  t.toLowerCase().includes("interview")
    ? "purple"
    : t.toLowerCase().includes("assessment")
      ? "blue"
      : t.toLowerCase().includes("deadline")
        ? "red"
        : "amber";
export function Reminders({ calendar = false }) {
  const qc = useQueryClient(),
    [params, setParams] = useSearchParams(),
    [edit, setEdit] = useState(null),
    [del, setDel] = useState(null),
    [busy, setBusy] = useState(false),
    [type, setType] = useState(""),
    [view, setView] = useState("Month"),
    [cursor, setCursor] = useState(new Date(today() + "T00:00:00")),
    [selected, setSelected] = useState(today());
  const query = useQuery({
    queryKey: ["reminders"],
    queryFn: () => get("/reminders"),
  });
  useEffect(() => {
    if (params.has("new")) setEdit({});
  }, [params]);
  const close = () => {
    setEdit(null);
    if (params.has("new")) setParams({}, { replace: true });
  };
  const complete = async (r) => {
    setBusy(true);
    try {
      await patch("/reminders/" + r.id + "/complete", {});
      qc.invalidateQueries();
      toast.success("Reminder completed");
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const list = (rows) =>
    rows.length ? (
      <div className="reminder-list">
        {rows.map((r) => (
          <article className="reminder-row" key={r.id}>
            <span className={"metric-icon " + typeColor(r.reminder_type)}>
              <CalendarDays size={20} />
            </span>
            <div className="reminder-info">
              <strong>{r.reminder_type}</strong>
              <small>
                {dateLabel(r.reminder_date)} ·{" "}
                <Link to={"/applications/" + r.application_id}>
                  Application #{r.application_id}
                </Link>
              </small>
              {r.description && <p>{r.description}</p>}
            </div>
            <div className="row-actions">
              {!r.completed && (
                <button
                  className="icon"
                  aria-label="Complete reminder"
                  disabled={busy}
                  onClick={() => complete(r)}
                >
                  <Check size={18} />
                </button>
              )}
              <button
                className="icon"
                aria-label="Edit reminder"
                onClick={() => setEdit(r)}
              >
                <Pencil size={17} />
              </button>
              <button
                className="icon"
                aria-label="Delete reminder"
                onClick={() => setDel(r)}
              >
                <Trash2 size={17} />
              </button>
            </div>
          </article>
        ))}
      </div>
    ) : (
      <Empty title="No reminders" description="You're all caught up." />
    );
  const first =
      view === "Month"
        ? startOfWeek(startOfMonth(cursor), { weekStartsOn: 1 })
        : startOfWeek(cursor, { weekStartsOn: 1 }),
    last =
      view === "Month"
        ? endOfWeek(endOfMonth(cursor), { weekStartsOn: 1 })
        : endOfWeek(cursor, { weekStartsOn: 1 });
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>{calendar ? "Calendar" : "Reminders"}</h1>
          <p>
            {calendar
              ? "Plan interviews, assessments and important dates."
              : "Keep important application milestones in sight."}
          </p>
        </div>
        <button className="primary" onClick={() => setEdit({})}>
          <Plus size={18} /> {calendar ? "Add event" : "Add reminder"}
        </button>
      </div>
      <QueryState query={query}>
        {(data) => {
          const rows = data.filter((r) => !type || r.reminder_type === type);
          return calendar ? (
            <div className="calendar-layout">
              <Section
                title={format(cursor, "MMMM yyyy")}
                action={
                  <div className="actions">
                    <button
                      onClick={() => setCursor(new Date(today() + "T00:00:00"))}
                    >
                      Today
                    </button>
                    <button
                      aria-label="Previous period"
                      onClick={() =>
                        setCursor(
                          view === "Month"
                            ? addMonths(cursor, -1)
                            : addDays(cursor, -7),
                        )
                      }
                    >
                      <ChevronLeft size={18} />
                    </button>
                    <button
                      aria-label="Next period"
                      onClick={() =>
                        setCursor(
                          view === "Month"
                            ? addMonths(cursor, 1)
                            : addDays(cursor, 7),
                        )
                      }
                    >
                      <ChevronRight size={18} />
                    </button>
                    <select
                      aria-label="Calendar view"
                      value={view}
                      onChange={(e) => setView(e.target.value)}
                    >
                      <option>Month</option>
                      <option>Week</option>
                    </select>
                  </div>
                }
              >
                <div className="calendar-grid">
                  {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map(
                    (d) => (
                      <div className="weekday" key={d}>
                        {d}
                      </div>
                    ),
                  )}
                  {eachDayOfInterval({ start: first, end: last }).map((d) => {
                    const day = format(d, "yyyy-MM-dd");
                    return (
                      <button
                        key={day}
                        className={
                          "calendar-day " +
                          (!isSameMonth(d, cursor) ? "outside " : "") +
                          (day === selected ? "active" : "")
                        }
                        onClick={() => setSelected(day)}
                      >
                        <span>{d.getDate()}</span>
                        {rows
                          .filter((r) => r.reminder_date === day)
                          .slice(0, 3)
                          .map((r) => (
                            <small
                              key={r.id}
                              className={typeColor(r.reminder_type)}
                            >
                              {r.reminder_type}
                            </small>
                          ))}
                      </button>
                    );
                  })}
                </div>
                <p className="muted calendar-note">
                  Dates shown in Asia/Kolkata.
                </p>
              </Section>
              <Section
                title={dateLabel(selected)}
                action={
                  <button
                    className="icon"
                    aria-label="Add event on selected date"
                    onClick={() => setEdit({})}
                  >
                    <Plus />
                  </button>
                }
              >
                {list(rows.filter((r) => r.reminder_date === selected))}
              </Section>
            </div>
          ) : (
            <>
              <div className="toolbar filter-only">
                <select
                  aria-label="Reminder type"
                  value={type}
                  onChange={(e) => setType(e.target.value)}
                >
                  <option value="">All reminder types</option>
                  {[
                    ...new Set([...types, ...data.map((r) => r.reminder_type)]),
                  ].map((t) => (
                    <option key={t}>{t}</option>
                  ))}
                </select>
                <span className="muted">
                  {rows.filter((r) => !r.completed).length} pending
                </span>
              </div>
              <div className="reminder-sections">
                {[
                  [
                    "Today",
                    rows.filter(
                      (r) => !r.completed && r.reminder_date === today(),
                    ),
                  ],
                  [
                    "Upcoming",
                    rows.filter(
                      (r) => !r.completed && r.reminder_date > today(),
                    ),
                  ],
                  [
                    "Overdue",
                    rows.filter(
                      (r) => !r.completed && r.reminder_date < today(),
                    ),
                  ],
                  ["Completed", rows.filter((r) => r.completed)],
                ].map(([title, items]) => (
                  <Section
                    title={title}
                    key={title}
                    action={<span className="count">{items.length}</span>}
                  >
                    {list(items)}
                  </Section>
                ))}
              </div>
            </>
          );
        }}
      </QueryState>
      {edit && (
        <ReminderForm
          item={edit.id ? edit : null}
          date={calendar ? selected : today()}
          onClose={close}
        />
      )}
      {del && (
        <Dialog title="Delete reminder?" onClose={() => setDel(null)}>
          <div className="dialog-body">
            <p>Remove this reminder from your calendar?</p>
            <div className="dialog-actions">
              <button onClick={() => setDel(null)}>Cancel</button>
              <Button
                className="danger"
                busy={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await remove("/reminders/" + del.id);
                    qc.invalidateQueries();
                    setDel(null);
                    toast.success("Reminder deleted");
                  } catch (e) {
                    toast.error(errorText(e));
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Delete
              </Button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
