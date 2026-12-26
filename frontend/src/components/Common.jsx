import { useEffect, useRef } from "react";
import { X, Inbox, AlertCircle, LoaderCircle } from "lucide-react";
import { errorText } from "../services/api";
export function Badge({ status }) {
  return (
    <span
      className={
        "badge " +
        (status.includes("Reject") || status === "Withdrawn"
          ? "red"
          : status === "Offered" || status === "Selected"
            ? "green"
            : status.includes("Interview") || status.includes("OA")
              ? "purple"
              : status === "Shortlisted"
                ? "blue"
                : "gray")
      }
    >
      <i />
      {status}
    </span>
  );
}
export function Empty({ title = "Nothing here yet", description, action }) {
  return (
    <div className="empty">
      <Inbox size={29} />
      <h3>{title}</h3>
      <p>{description}</p>
      {action}
    </div>
  );
}
export function Loading() {
  return (
    <div className="skeleton-list" aria-label="Loading" aria-busy="true">
      {[1, 2, 3].map((i) => (
        <div className="skeleton" key={i} />
      ))}
    </div>
  );
}
export function Failure({ error, retry }) {
  return (
    <div className="failure">
      <AlertCircle size={18} />
      <span>{errorText(error)}</span>
      {retry && <button onClick={retry}>Retry</button>}
    </div>
  );
}
export function QueryState({ query, children }) {
  return query.isPending ? (
    <Loading />
  ) : query.isError ? (
    <Failure error={query.error} retry={query.refetch} />
  ) : (
    children(query.data)
  );
}
export function Dialog({ title, children, onClose }) {
  const ref = useRef(null);
  useEffect(() => {
    ref.current?.showModal();
    return () => ref.current?.close();
  }, []);
  return (
    <dialog ref={ref} onCancel={onClose} className="dialog">
      <div className="dialog-head">
        <h2>{title}</h2>
        <button className="icon" aria-label="Close" onClick={onClose}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
export function Button({ children, busy = false, ...props }) {
  return (
    <button {...props} disabled={busy || props.disabled}>
      {busy && <LoaderCircle className="spin" size={16} />} {children}
    </button>
  );
}
export function Section({ title, subtitle, action, children }) {
  return (
    <section className="panel">
      <header className="section-head">
        <div>
          <h2>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}
export function Period({ value, onChange }) {
  return (
    <div className="period" aria-label="Date range">
      {["Last 7 days", "Last 30 days", "This month", "All time"].map((p) => (
        <button
          key={p}
          className={p === value ? "selected" : ""}
          onClick={() => onChange(p)}
        >
          {p}
        </button>
      ))}
    </div>
  );
}
