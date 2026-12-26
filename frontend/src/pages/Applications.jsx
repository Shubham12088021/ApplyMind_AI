import { useState, useEffect, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Link,
  useSearchParams,
  useParams,
  useNavigate,
} from "react-router-dom";
import {
  Plus,
  Search,
  LayoutList,
  Columns3,
  Upload,
  Download,
  Pencil,
  Trash2,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Filter,
  Sparkles,
} from "lucide-react";
import toast from "react-hot-toast";
import {
  get,
  post,
  patch,
  remove,
  downloadCSV,
  errorText,
} from "../services/api";
import {
  Badge,
  Dialog,
  Button,
  Empty,
  QueryState,
  Section,
} from "../components/Common";
import {
  statuses,
  groups,
  groupTarget,
  dateLabel,
  money,
  today,
} from "../utils";
const fields = [
  ["company_name", "Company"],
  ["job_role", "Job role"],
  ["location", "Location"],
  ["employment_type", "Employment type"],
  ["work_mode", "Work mode"],
  ["stipend", "Monthly stipend", "number"],
  ["salary_lpa", "Annual salary (LPA)", "number"],
  ["currency", "Currency"],
  ["applied_date", "Applied date", "date"],
  ["application_platform", "Platform"],
  ["recruiter_email", "Recruiter email", "email"],
  ["job_url", "Job URL", "url"],
  ["required_skills", "Skills (comma separated)"],
  ["job_description", "Job description", "textarea"],
  ["responsibilities", "Responsibilities", "textarea"],
  ["eligibility_criteria", "Eligibility criteria", "textarea"],
  ["interview_feedback", "Interview feedback", "textarea"],
  ["notes", "Notes", "textarea"],
];
export function ApplicationForm({ app, onClose, onSaved }) {
  const [manual, setManual] = useState(!!app);
  const [sentence, setSentence] = useState("");
  const [failure, setFailure] = useState("");
  const [data, setData] = useState(() =>
      Object.fromEntries(
        fields.map(([k]) => [
          k,
          Array.isArray(app?.[k])
            ? app[k].join(", ")
            : (app?.[k] ?? (!app && k === "applied_date" ? today() : "")),
        ]),
      ),
    ),
    [busy, setBusy] = useState(false);
  const qc = useQueryClient();
  async function saveSentence(e) {
    e.preventDefault();
    if (busy || !sentence.trim()) return;
    setBusy(true);
    setFailure("");
    try {
      const saved = await post("/applications/from-text", { message: sentence.trim() }, { timeout: 180000 });
      await qc.invalidateQueries();
      toast.success(saved.company_name + " application saved");
      onSaved?.(saved);
      onClose();
    } catch (e) {
      setFailure(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setFailure("");
    try {
      const body = {
        ...data,
        required_skills: data.required_skills
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      };
      for (const k of Object.keys(body)) if (body[k] === "") body[k] = null;
      const saved = app
        ? await patch("/applications/" + app.id, body, { timeout: 180000 })
        : await post("/applications", body, { timeout: 180000 });
      toast.success(app ? "Application updated" : "Application added");
      qc.invalidateQueries();
      onSaved?.(saved);
      onClose();
    } catch (e) {
      setFailure(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      title={app ? "Edit application" : "Add application"}
      onClose={onClose}
    >
      {!app && !manual ? (
        <form className="dialog-body" onSubmit={saveSentence}>
          <div className="quick-entry-intro">
            <span className="assistant-logo"><Sparkles size={20} /></span>
            <div>
              <h3>Just tell us where you applied</h3>
              <p className="muted">Write in English, Hindi or Hinglish. ApplyMind will extract and save the details automatically.</p>
            </div>
          </div>
          <label>
            Your application
            <textarea autoFocus rows={5} maxLength={2000} required
              value={sentence} onChange={(e) => { setSentence(e.target.value); setFailure(""); }}
              placeholder="Aaj maine Google mein AI Intern ke liye apply kiya hai, Pune location, ₹35k stipend, LinkedIn se."
              disabled={busy} />
          </label>
          <p className="muted">Include any details you know. Missing optional fields can be added later.</p>
          {failure && <p className="failure" role="alert">{failure}</p>}
          <div className="dialog-actions quick-entry-actions">
            <button type="button" disabled={busy} onClick={() => { setFailure(""); setManual(true); }}>Enter manually</button>
            <Button className="primary" busy={busy} disabled={!sentence.trim()}><Sparkles size={17} /> {busy ? "Saving..." : "Save application"}</Button>
          </div>
        </form>
      ) : (
      <form className="dialog-body" onSubmit={submit}>
        {!app && <button type="button" disabled={busy} onClick={() => { setFailure(""); setManual(false); }}><Sparkles size={16}/> Use a sentence instead</button>}
        <div className="form-grid">
          {fields.map(([k, label, type]) => (
            <label key={k} className={type === "textarea" ? "wide" : ""}>
              {label}
              {k === "company_name" && " *"}
              {type === "textarea" ? (
                <textarea
                  rows={3}
                  value={data[k]}
                  onChange={(e) => setData({ ...data, [k]: e.target.value })}
                />
              ) : (
                <input
                  type={type || "text"}
                  required={k === "company_name"}
                  maxLength={k === "currency" ? 3 : undefined}
                  min={type === "number" ? 0 : undefined}
                  step={type === "number" ? "0.01" : undefined}
                  value={data[k]}
                  onChange={(e) => setData({ ...data, [k]: e.target.value })}
                />
              )}
            </label>
          ))}
        </div>
        {failure && <p className="failure" role="alert">{failure}</p>}
        <div className="dialog-actions">
          <button type="button" disabled={busy} onClick={onClose}>
            Cancel
          </button>
          <Button className="primary" busy={busy}>
            Save application
          </Button>
        </div>
      </form>
      )}
    </Dialog>
  );
}
export function Applications() {
  const [params, setParams] = useSearchParams(),
    [view, setView] = useState("table"),
    [page, setPage] = useState(1),
    [search, setSearch] = useState(params.get("q") || ""),
    [status, setStatus] = useState(""),
    [role, setRole] = useState(""),
    [location, setLocation] = useState(""),
    [from, setFrom] = useState(""),
    [to, setTo] = useState(""),
    [sort, setSort] = useState("applied_date"),
    [direction, setDirection] = useState("desc"),
    [advanced, setAdvanced] = useState(false),
    [edit, setEdit] = useState(null),
    [del, setDel] = useState(null),
    [busy, setBusy] = useState(false);
  const qc = useQueryClient(),
    file = useRef(null),
    nav = useNavigate();
  useEffect(() => {
    setSearch(params.get("q") || "");
    if (params.get("new")) setEdit({});
  }, [params]);
  const filters = {
    ...(search ? { company_name: search } : {}),
    ...(status ? { application_status: status } : {}),
    ...(role ? { job_role: role } : {}),
    ...(location ? { location } : {}),
    ...(from ? { date_from: from } : {}),
    ...(to ? { date_to: to } : {}),
    sort_by: sort,
    direction,
    page,
    page_size: view === "table" ? 15 : 200,
  };
  const query = useQuery({
    queryKey: ["applications", filters, view],
    queryFn: async () => {
      if (view === "table") return get("/applications", filters);
      let all = [],
        i = 1,
        batch;
      do {
        batch = await get("/applications", { ...filters, page: i++ });
        all.push(...batch);
      } while (batch.length === 200);
      return all;
    },
  });
  const update = async (id, value) => {
    if (busy) return;
    setBusy(true);
    try {
      await patch("/applications/" + id + "/status", {
        application_status: value,
      });
      qc.invalidateQueries();
      toast.success("Status updated");
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const close = () => {
    setEdit(null);
    if (params.has("new")) {
      const next = new URLSearchParams(params);
      next.delete("new");
      setParams(next, { replace: true });
    }
  };
  const destroy = async () => {
    setBusy(true);
    try {
      await remove("/applications/" + del.id);
      qc.invalidateQueries();
      setDel(null);
      toast.success("Application deleted");
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const importFile = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    setBusy(true);
    try {
      const data = new FormData();
      data.append("file", f);
      const result = await post("/applications/import", data);
      toast.success("Imported " + result.saved + " applications");
      if (result.errors?.length) toast.error(result.errors.join("; "));
      qc.invalidateQueries();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  };
  const change = (setter, v) => {
    setter(v);
    setPage(1);
  };
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Applications</h1>
          <p>Manage your opportunities and track each stage.</p>
        </div>
        <div className="actions">
          <input
            type="file"
            accept=".csv"
            hidden
            ref={file}
            onChange={importFile}
          />
          <button onClick={() => file.current.click()} disabled={busy}>
            <Upload size={17} /> Import
          </button>
          <button
            onClick={() =>
              downloadCSV(filters).catch((e) => toast.error(errorText(e)))
            }
          >
            <Download size={17} /> Export
          </button>
          <button className="primary" onClick={() => setEdit({})}>
            <Plus size={18} /> Add application
          </button>
        </div>
      </div>
      <section className="panel application-panel">
        <div className="toolbar">
          <div className="search-box">
            <Search size={17} />
            <input
              placeholder="Search companies"
              aria-label="Search companies"
              value={search}
              onChange={(e) => change(setSearch, e.target.value)}
            />
          </div>
          <select
            aria-label="Filter status"
            value={status}
            onChange={(e) => change(setStatus, e.target.value)}
          >
            <option value="">All statuses</option>
            {statuses.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
          <button onClick={() => setAdvanced(!advanced)}>
            <Filter size={16} /> Filters
          </button>
          <div className="view-switch">
            <button
              className={view === "table" ? "selected" : ""}
              aria-label="Table view"
              onClick={() => change(setView, "table")}
            >
              <LayoutList size={18} />
            </button>
            <button
              className={view === "board" ? "selected" : ""}
              aria-label="Kanban view"
              onClick={() => change(setView, "board")}
            >
              <Columns3 size={18} />
            </button>
          </div>
        </div>
        {advanced && (
          <div className="advanced">
            <label>
              Role
              <input
                value={role}
                onChange={(e) => change(setRole, e.target.value)}
              />
            </label>
            <label>
              Location
              <input
                value={location}
                onChange={(e) => change(setLocation, e.target.value)}
              />
            </label>
            <label>
              From
              <input
                type="date"
                value={from}
                onChange={(e) => change(setFrom, e.target.value)}
              />
            </label>
            <label>
              To
              <input
                type="date"
                value={to}
                onChange={(e) => change(setTo, e.target.value)}
              />
            </label>
            <label>
              Sort by
              <select
                value={sort}
                onChange={(e) => change(setSort, e.target.value)}
              >
                {[
                  "applied_date",
                  "company_name",
                  "stipend",
                  "location",
                  "application_status",
                ].map((s) => (
                  <option key={s} value={s}>
                    {s.replaceAll("_", " ")}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Order
              <select
                value={direction}
                onChange={(e) => change(setDirection, e.target.value)}
              >
                <option value="desc">Descending</option>
                <option value="asc">Ascending</option>
              </select>
            </label>
          </div>
        )}
        <QueryState query={query}>
          {(data) =>
            !data.length ? (
              <Empty
                title="No applications found"
                description="Try another filter or add an application."
                action={
                  <button className="primary" onClick={() => setEdit({})}>
                    <Plus size={16} /> Add application
                  </button>
                }
              />
            ) : view === "table" ? (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      {[
                        "Company",
                        "Job role",
                        "Location",
                        "Employment",
                        "Compensation",
                        "Applied",
                        "Status",
                        "Actions",
                      ].map((t) => (
                        <th key={t}>{t}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.map((a) => (
                      <tr key={a.id}>
                        <td>
                          <Link
                            className="company-cell"
                            to={"/applications/" + a.id}
                          >
                            <span className="company-icon">
                              {a.company_name[0]}
                            </span>
                            <strong>{a.company_name}</strong>
                          </Link>
                        </td>
                        <td>{a.job_role || "—"}</td>
                        <td>{a.location || "—"}</td>
                        <td>{a.employment_type || "—"}</td>
                        <td>{money(a)}</td>
                        <td>{dateLabel(a.applied_date)}</td>
                        <td>
                          <select
                            className="status-select"
                            aria-label={"Status for " + a.company_name}
                            value={a.application_status}
                            onChange={(e) => update(a.id, e.target.value)}
                            disabled={busy}
                          >
                            {statuses.map((s) => (
                              <option key={s}>{s}</option>
                            ))}
                          </select>
                        </td>
                        <td>
                          <div className="row-actions">
                            <button
                              className="icon"
                              aria-label={"Edit " + a.company_name}
                              onClick={() => setEdit(a)}
                            >
                              <Pencil size={16} />
                            </button>
                            <button
                              className="icon"
                              aria-label={"Delete " + a.company_name}
                              onClick={() => setDel(a)}
                            >
                              <Trash2 size={16} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <div className="pagination">
                  <span>
                    Page {page} · {data.length} applications
                  </span>
                  <button
                    disabled={page === 1}
                    onClick={() => setPage(page - 1)}
                  >
                    <ArrowLeft size={16} /> Previous
                  </button>
                  <button
                    disabled={data.length < 15}
                    onClick={() => setPage(page + 1)}
                  >
                    Next <ArrowRight size={16} />
                  </button>
                </div>
              </div>
            ) : (
              <div className="kanban">
                {groups.map(([name, values]) => (
                  <div
                    className="kanban-column"
                    key={name}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => {
                      e.preventDefault();
                      const id = Number(e.dataTransfer.getData("text/plain"));
                      if (data.some((a) => a.id === id))
                        update(id, groupTarget(name));
                    }}
                  >
                    <h3>
                      {name}
                      <span>
                        {
                          data.filter((a) =>
                            values.includes(a.application_status),
                          ).length
                        }
                      </span>
                    </h3>
                    {data
                      .filter((a) => values.includes(a.application_status))
                      .map((a) => (
                        <article
                          className="kanban-card"
                          key={a.id}
                          draggable={!busy}
                          onDragStart={(e) =>
                            e.dataTransfer.setData("text/plain", String(a.id))
                          }
                        >
                          <Link to={"/applications/" + a.id}>
                            <strong>{a.company_name}</strong>
                            <p>{a.job_role || "Role not provided"}</p>
                          </Link>
                          <Badge status={a.application_status} />
                          <select
                            aria-label={"Move " + a.company_name}
                            value={a.application_status}
                            onChange={(e) => update(a.id, e.target.value)}
                          >
                            {statuses.map((s) => (
                              <option key={s}>{s}</option>
                            ))}
                          </select>
                        </article>
                      ))}
                  </div>
                ))}
              </div>
            )
          }
        </QueryState>
      </section>
      {edit && <ApplicationForm app={edit.id ? edit : null} onClose={close} />}
      {del && (
        <Dialog title="Delete application?" onClose={() => setDel(null)}>
          <div className="dialog-body">
            <p>
              Delete {del.company_name} and its associated history and
              reminders?
            </p>
            <div className="dialog-actions">
              <button onClick={() => setDel(null)}>Cancel</button>
              <Button className="danger" busy={busy} onClick={destroy}>
                Delete application
              </Button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
export function ApplicationDetails() {
  const { id } = useParams(),
    nav = useNavigate(),
    qc = useQueryClient(),
    [edit, setEdit] = useState(false),
    [del, setDel] = useState(false),
    [busy, setBusy] = useState(false);
  const app = useQuery({
      queryKey: ["applications", id],
      queryFn: () => get("/applications/" + id),
    }),
    history = useQuery({
      queryKey: ["applications", id, "history"],
      queryFn: () => get("/applications/" + id + "/history"),
    }),
    reminders = useQuery({
      queryKey: ["reminders"],
      queryFn: () => get("/reminders"),
    });
  return (
    <QueryState query={app}>
      {(a) => (
        <>
          <Link className="text-link" to="/applications">
            <ArrowLeft size={17} /> Applications
          </Link>
          <div className="page-heading">
            <div>
              <h1>{a.company_name}</h1>
              <p>
                {a.job_role || "Role not provided"} ·{" "}
                {a.location || "Location not provided"}
              </p>
            </div>
            <div className="actions">
              <button
                onClick={() =>
                  nav(
                    "/chat?prompt=" +
                      encodeURIComponent(
                        "Show application #" + a.id + " details",
                      ),
                  )
                }
              >
                Ask AI
              </button>
              <button onClick={() => setEdit(true)}>
                <Pencil size={17} /> Edit
              </button>
              <button className="danger" onClick={() => setDel(true)}>
                <Trash2 size={16} /> Delete
              </button>
            </div>
          </div>
          <div className="grid-main">
            <Section
              title="Application details"
              action={<Badge status={a.application_status} />}
            >
              <div className="detail-grid">
                {fields
                  .filter(([k, , type]) => type !== "textarea")
                  .map(([k, l]) => (
                    <div key={k}>
                      <small>{l}</small>
                      <strong>
                        {k === "job_url" &&
                        a[k] &&
                        /^https?:\/\//i.test(a[k]) ? (
                          <a
                            href={a[k]}
                            target="_blank"
                            rel="noopener noreferrer"
                          >
                            Open job link <ArrowUpRight size={14} />
                          </a>
                        ) : Array.isArray(a[k]) ? (
                          a[k].join(", ")
                        ) : (
                          (a[k] ?? "Not provided")
                        )}
                      </strong>
                    </div>
                  ))}
              </div>
              {fields
                .filter(([, , t]) => t === "textarea")
                .map(([k, l]) => (
                  <div className="detail-text" key={k}>
                    <h3>{l}</h3>
                    <p>{a[k] || "Not provided"}</p>
                  </div>
                ))}
            </Section>
            <div className="stack">
              <Section title="Update status">
                <select
                  value={a.application_status}
                  disabled={busy}
                  onChange={async (e) => {
                    setBusy(true);
                    try {
                      await patch("/applications/" + id + "/status", {
                        application_status: e.target.value,
                      });
                      qc.invalidateQueries();
                      toast.success("Status updated");
                    } catch (err) {
                      toast.error(errorText(err));
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  {statuses.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              </Section>
              <Section title="Status timeline">
                <QueryState query={history}>
                  {(rows) => (
                    <div className="timeline">
                      {rows.map((h) => (
                        <div key={h.id}>
                          <i />
                          <div>
                            <strong>{h.new_status}</strong>
                            <small>{dateLabel(h.updated_at)}</small>
                            {h.remarks && <p>{h.remarks}</p>}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </QueryState>
              </Section>
              <Section title="Associated reminders">
                <QueryState query={reminders}>
                  {(rows) =>
                    rows.filter((r) => r.application_id === a.id).length ? (
                      rows
                        .filter((r) => r.application_id === a.id)
                        .map((r) => (
                          <p key={r.id}>
                            {r.reminder_type} · {dateLabel(r.reminder_date)}
                          </p>
                        ))
                    ) : (
                      <Empty title="No reminders" />
                    )
                  }
                </QueryState>
              </Section>
            </div>
          </div>
          {edit && <ApplicationForm app={a} onClose={() => setEdit(false)} />}
          {del && (
            <Dialog title="Delete application?" onClose={() => setDel(false)}>
              <div className="dialog-body">
                <p>This removes the application and associated records.</p>
                <div className="dialog-actions">
                  <button onClick={() => setDel(false)}>Cancel</button>
                  <Button
                    className="danger"
                    busy={busy}
                    onClick={async () => {
                      setBusy(true);
                      try {
                        await remove("/applications/" + id);
                        qc.invalidateQueries();
                        nav("/applications");
                      } catch (e) {
                        toast.error(errorText(e));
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
      )}
    </QueryState>
  );
}
