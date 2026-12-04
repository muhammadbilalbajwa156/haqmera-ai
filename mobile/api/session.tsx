/** Authentication state for the whole app. Protected screens render only with a verified session. */
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import * as auth from "./auth";
import { LOCAL_DEV_LOGIN } from "./config";
import { bindSession } from "./client";

type Status = "loading" | "signed_out" | "signed_in";
type AuthContextValue = {
  status: Status;
  session: auth.AuthSession | null;
  register: (email: string, password: string) => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  loginLocal: (token: string) => Promise<void>;
  resetPassword: (email: string) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children, onSignOut }: { children: React.ReactNode; onSignOut?: () => void }) {
  const [session, setSession] = useState<auth.AuthSession | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const ref = useRef<auth.AuthSession | null>(null);
  const unbind = useRef<() => void>(undefined);

  const update = useCallback((next: auth.AuthSession | null) => {
    ref.current = next;
    setSession(next);
    setStatus(next ? "signed_in" : "signed_out");
  }, []);

  const establish = useCallback((next: auth.AuthSession | null) => {
    unbind.current?.();
    unbind.current = next ? bindSession({ get: () => ref.current, set: update }) : undefined;
    update(next);
  }, [update]);

  useEffect(() => {
    establish(LOCAL_DEV_LOGIN ? null : auth.loadSession());
    return () => unbind.current?.();
  }, [establish]);

  const start = useCallback(
    (next: auth.AuthSession) => {
      auth.saveSession(next);
      establish(next);
    },
    [establish],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      session,
      register: async (email, password) => start(await auth.signUp(email.trim(), password)),
      login: async (email, password) => start(await auth.signIn(email.trim(), password)),
      loginLocal: async (token) => establish(await auth.signInLocal(token.trim())),
      resetPassword: (email) => auth.sendPasswordReset(email.trim()),
      logout: () => {
        auth.saveSession(null);
        establish(null);
        onSignOut?.(); // clear protected local state
      },
    }),
    [status, session, start, establish, onSignOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth outside AuthProvider");
  return value;
}
