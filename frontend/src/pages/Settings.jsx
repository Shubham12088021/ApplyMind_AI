import { useState } from "react";
import { useOutletContext, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Moon,
  Sun,
  Download,
  LogOut,
  ShieldCheck,
  Eye,
  EyeOff,
} from "lucide-react";
import toast from "react-hot-toast";
import { useAuth } from "../context/Auth";
import {
  api,
  patch,
  health,
  downloadCSV,
  errorText,
  clearTokens,
} from "../services/api";
import { Button, Section } from "../components/Common";
export function SettingsPage() {
  const { user, setUser, signOut } = useAuth(),
    { theme, setTheme } = useOutletContext(),
    nav = useNavigate(),
    [name, setName] = useState(user.name),
    [busy, setBusy] = useState(false),
    [old, setOld] = useState(""),
    [next, setNext] = useState(""),
    [show, setShow] = useState(false);
  const ai = useQuery({
    queryKey: ["ai-health"],
    queryFn: health,
    retry: false,
  });
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Settings</h1>
          <p>Manage your account and workspace preferences.</p>
        </div>
      </div>
      <div className="settings-grid">
        <Section title="Profile" subtitle="Manage your account information">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setBusy(true);
              try {
                setUser(await patch("/auth/me", { name }));
                toast.success("Profile saved");
              } catch (err) {
                toast.error(errorText(err));
              } finally {
                setBusy(false);
              }
            }}
          >
            <label>
              Full name
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <label>
              Email
              <input readOnly value={user.email} />
            </label>
            <Button className="primary" busy={busy}>
              Save changes
            </Button>
          </form>
        </Section>
        <Section title="Security" subtitle="Change your account password">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setBusy(true);
              try {
                await api.put("/auth/change-password", {
                  old_password: old,
                  new_password: next,
                });
                toast.success("Password changed. Sign in again.");
                clearTokens();
                setUser(null);
                nav("/login");
              } catch (err) {
                toast.error(errorText(err));
              } finally {
                setBusy(false);
              }
            }}
          >
            <label>
              Current password
              <input
                required
                type={show ? "text" : "password"}
                value={old}
                onChange={(e) => setOld(e.target.value)}
              />
            </label>
            <label>
              New password
              <input
                required
                minLength={8}
                type={show ? "text" : "password"}
                value={next}
                onChange={(e) => setNext(e.target.value)}
              />
            </label>
            <button type="button" onClick={() => setShow(!show)}>
              {show ? <EyeOff size={16} /> : <Eye size={16} />}{" "}
              {show ? "Hide" : "Show"} passwords
            </button>
            <Button className="primary" busy={busy}>
              Change password
            </Button>
          </form>
        </Section>
        <Section title="Appearance">
          <div className="theme-options">
            {[
              ["light", Sun],
              ["dark", Moon],
            ].map(([t, Icon]) => (
              <button
                key={t}
                className={theme === t ? "selected" : ""}
                onClick={() => setTheme(t)}
              >
                <Icon size={22} />
                {t}
              </button>
            ))}
          </div>
          <p className="muted">Timezone: Asia/Kolkata (IST)</p>
        </Section>
        <Section title="AI connection">
          <p>
            <ShieldCheck size={18} />{" "}
            {ai.isPending
              ? "Checking…"
              : ai.isError
                ? "Local AI unavailable"
                  : ai.data.provider === "groq" ? "Connected to Groq" : "Connected to Ollama " + ai.data.ollama}
          </p>
          <p className="muted">
            {ai.data?.model || "Model information unavailable"}
          </p>
          <button onClick={() => ai.refetch()}>Check connection</button>
        </Section>
        <Section title="Data and session">
          <button
            onClick={() =>
              downloadCSV().catch((e) => toast.error(errorText(e)))
            }
          >
            <Download size={17} /> Export applications
          </button>
          <button
            className="danger"
            onClick={() =>
              signOut()
                .catch(() => {})
                .finally(() => nav("/login"))
            }
          >
            <LogOut size={17} /> Sign out
          </button>
        </Section>
      </div>
    </>
  );
}
