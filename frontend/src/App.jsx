import { Routes, Route, Navigate } from "react-router-dom";
import { lazy, Suspense } from "react";
import { useAuth } from "./context/Auth";
import { Layout } from "./components/Layout";
import { AuthPage } from "./pages/AuthPages";
import { Loading } from "./components/Common";
const Dashboard = lazy(() =>
  import("./pages/Dashboard").then((m) => ({ default: m.Dashboard })),
);
const Applications = lazy(() =>
  import("./pages/Applications").then((m) => ({ default: m.Applications })),
);
const ApplicationDetails = lazy(() =>
  import("./pages/Applications").then((m) => ({
    default: m.ApplicationDetails,
  })),
);
const Analytics = lazy(() =>
  import("./pages/Analytics").then((m) => ({ default: m.Analytics })),
);
const Reminders = lazy(() =>
  import("./pages/Reminders").then((m) => ({ default: m.Reminders })),
);
const SettingsPage = lazy(() =>
  import("./pages/Settings").then((m) => ({ default: m.SettingsPage })),
);
const Chat = lazy(() =>
  import("./pages/Chat").then((m) => ({ default: m.Chat })),
);
function Protected() {
  const { loading, user } = useAuth();
  return loading ? (
    <div className="boot">
      <Loading />
    </div>
  ) : user ? (
    <Layout />
  ) : (
    <Navigate to="/login" replace />
  );
}
export default function App() {
  return (
    <Suspense
      fallback={
        <div className="boot">
          <Loading />
        </div>
      }
    >
      <Routes>
        <Route path="/login" element={<AuthPage />} />
        <Route path="/register" element={<AuthPage register />} />
        <Route element={<Protected />}>
          <Route index element={<Dashboard />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="/applications/:id" element={<ApplicationDetails />} />
          <Route path="/chat" element={<Chat />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/calendar" element={<Reminders calendar />} />
          <Route path="/reminders" element={<Reminders />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}
