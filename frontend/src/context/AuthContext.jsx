import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import api, { tokenStore, errorMessage } from "../services/api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [expired, setExpired] = useState(false);
  const [isDemoSession, setIsDemoSession] = useState(false);
  const [demoError, setDemoError] = useState("");
  const demoRequest = useRef(null);

  const startDemoSession = useCallback(async () => {
    if (demoRequest.current) return demoRequest.current;
    demoRequest.current = (async () => {
      try {
        const { data: tokenData } = await api.post("/auth/demo-session");
        tokenStore.set(tokenData.access_token, true);
        const { data: currentUser } = await api.get("/auth/me");
        setUser(currentUser);
        setIsDemoSession(true);
        setExpired(false);
        setDemoError("");
        return currentUser;
      } catch (error) {
        tokenStore.clear();
        setUser(null);
        setIsDemoSession(false);
        setDemoError(errorMessage(error, "Unable to initialize the NextPay workspace session."));
        throw error;
      } finally {
        demoRequest.current = null;
      }
    })();
    return demoRequest.current;
  }, []);

  const loadUser = useCallback(async () => {
    setLoading(true);
    try {
      const existingToken = tokenStore.get();
      if (existingToken) {
        try {
          const { data } = await api.get("/auth/me");
          setUser(data);
          setIsDemoSession(tokenStore.isDemo());
          setDemoError("");
          return data;
        } catch {
          tokenStore.clear();
        }
      }
      return await startDemoSession();
    } catch {
      return null;
    } finally {
      setLoading(false);
    }
  }, [startDemoSession]);

  useEffect(() => {
    loadUser();
    const onExpired = () => {
      tokenStore.clear();
      setLoading(true);
      startDemoSession()
        .catch(() => setExpired(true))
        .finally(() => setLoading(false));
    };
    window.addEventListener("auth:expired", onExpired);
    return () => window.removeEventListener("auth:expired", onExpired);
  }, [loadUser, startDemoSession]);

  const login = async (email, password) => {
    const { data } = await api.post("/auth/login", { email, password });
    tokenStore.set(data.access_token, false);
    const { data: currentUser } = await api.get("/auth/me");
    setUser(currentUser);
    setIsDemoSession(false);
    setExpired(false);
    setDemoError("");
    return currentUser;
  };

  const register = async (payload) => {
    await api.post("/auth/register", payload);
    return login(payload.email, payload.password);
  };

  const logout = async () => {
    try {
      await api.post("/auth/logout");
    } catch {
      /* The local token is discarded even if it is already invalid. */
    }
    tokenStore.clear();
    setUser(null);
    setIsDemoSession(false);
    await startDemoSession();
  };

  const retryDemoSession = async () => {
    setLoading(true);
    try {
      return await startDemoSession();
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthContext.Provider value={{
      user, loading, expired, isDemoSession, demoError, login, register, logout, setExpired, retryDemoSession,
    }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
