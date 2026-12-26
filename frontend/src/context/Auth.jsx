import { createContext, useContext, useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { login, logout, restore, clearTokens } from "../services/api";
const Auth = createContext(null);
export function AuthProvider({ children }) {
  const [user, setUser] = useState(null),
    [loading, setLoading] = useState(true);
  const qc = useQueryClient();
  useEffect(() => {
    restore()
      .then(setUser)
      .catch(() => {})
      .finally(() => setLoading(false));
    const expired = () => {
      clearTokens();
      setUser(null);
      qc.clear();
    };
    window.addEventListener("auth-expired", expired);
    return () => window.removeEventListener("auth-expired", expired);
  }, [qc]);
  return (
    <Auth.Provider
      value={{
        user,
        loading,
        setUser,
        signIn: async (data) => {
          qc.clear();
          setUser(await login(data));
        },
        signOut: async () => {
          try {
            await logout();
          } finally {
            setUser(null);
            qc.clear();
          }
        },
      }}
    >
      {children}
    </Auth.Provider>
  );
}
export const useAuth = () => useContext(Auth);
