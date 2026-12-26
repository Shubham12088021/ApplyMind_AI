import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { Eye, EyeOff, Layers3, Sparkles, ArrowRight } from "lucide-react";
import toast from "react-hot-toast";
import { useAuth } from "../context/Auth";
import { post, errorText } from "../services/api";
import { Button } from "../components/Common";
export function AuthPage({ register = false }) {
  const { user, signIn } = useAuth(),
    navigate = useNavigate(),
    [show, setShow] = useState(false);
  const schema = z.object({
    email: z.email(),
    password: z.string().min(register ? 8 : 1),
    ...(register ? { name: z.string().trim().min(1).max(150) } : {}),
  });
  const {
    register: field,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm({ resolver: zodResolver(schema) });
  if (user) return <Navigate to="/" replace />;
  const submit = async (data) => {
    try {
      if (register) {
        await post("/auth/register", data);
        toast.success("Account created");
      }
      await signIn({ email: data.email, password: data.password });
      navigate("/");
    } catch (e) {
      toast.error(errorText(e));
    }
  };
  return (
    <main className="auth-shell">
      <aside className="auth-art">
        <div className="brand">
          <span className="logo">
            <Layers3 />
          </span>{" "}
          ApplyMind <b>AI</b>
        </div>
        <div className="auth-copy">
          <div className="auth-kicker">
            <Sparkles size={17} /> YOUR CAREER, ORGANIZED
          </div>
          <h1>
            Make your next move
            <br />
            with confidence.
          </h1>
          <p>
            One place for applications, interviews and thoughtful AI-assisted
            career tracking.
          </p>
          <div className="auth-preview">
            <div className="preview-icon">
              <Sparkles />
            </div>
            <div>
              <strong>Ask ApplyMind</strong>
              <p>“Which roles match my interests?”</p>
            </div>
            <ArrowRight size={20} />
          </div>
        </div>
        <footer>ApplyMind AI · Your personal career workspace</footer>
      </aside>
      <section className="auth-form">
        <div className="auth-card">
          <div className="brand mobile-brand">
            <span className="logo">
              <Layers3 />
            </span>{" "}
            ApplyMind AI
          </div>
          <h1>{register ? "Create your account" : "Welcome back"}</h1>
          <p>
            {register
              ? "Start organizing your career journey."
              : "Sign in to your career workspace."}
          </p>
          <form onSubmit={handleSubmit(submit)}>
            {register && (
              <label>
                Full name
                <input autoComplete="name" {...field("name")} />
                {errors.name && <small>{errors.name.message}</small>}
              </label>
            )}
            <label>
              Email address
              <input
                type="email"
                placeholder="you@example.com"
                autoComplete="email"
                {...field("email")}
              />
              {errors.email && <small>{errors.email.message}</small>}
            </label>
            <label>
              Password
              <div className="password">
                <input
                  type={show ? "text" : "password"}
                  autoComplete={register ? "new-password" : "current-password"}
                  placeholder="Enter password"
                  {...field("password")}
                />
                <button
                  type="button"
                  className="icon"
                  aria-label={show ? "Hide password" : "Show password"}
                  onClick={() => setShow(!show)}
                >
                  {show ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
              {errors.password && <small>{errors.password.message}</small>}
            </label>
            <Button className="primary full" busy={isSubmitting}>
              {register ? "Create account" : "Sign in"}
              <ArrowRight size={17} />
            </Button>
          </form>
          <p className="auth-switch">
            {register ? "Already have an account?" : "New to ApplyMind?"}{" "}
            <Link to={register ? "/login" : "/register"}>
              {register ? "Sign in" : "Create an account"}
            </Link>
          </p>
        </div>
      </section>
    </main>
  );
}
