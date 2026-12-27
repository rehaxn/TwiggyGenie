"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Check, ChevronDown, LogOut, MapPin, X } from "lucide-react";
import s from "./account.module.css";

export type Profile = {
  city: string;
  address?: string;
  diet: "veg" | "nonveg" | "jain" | "eggetarian";
  budget: number;
  allergens: string[];
  lat?: number;
  lng?: number;
};

type Props = {
  token: string;
  profile: Profile;
  guest: boolean;
  close: () => void;
  changed: (token: string, profile: Profile, guest: boolean) => void;
};

const cities = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
const allergens = ["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"];
const tabs = { profile: "Preferences", login: "Sign in", signup: "Sign up" };
type Mode = keyof typeof tabs;

async function api<T>(path: string, method: string, body?: unknown, token?: string): Promise<T> {
  const response = await fetch("/api/" + path, {
    method,
    headers: {
      ...(token && { Authorization: "Bearer " + token }),
      ...(body !== undefined && { "Content-Type": "application/json" }),
    },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) {
    const detail = data?.detail;
    if (typeof detail === "string") throw new Error(detail);
    if (Array.isArray(detail) && detail[0]?.msg) throw new Error(detail[0].msg);
    throw new Error("Could not reach Twiggy. Please try again.");
  }
  return data;
}

export default function Account({ token, profile, guest, close, changed }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState<Mode>("profile");
  const [draft, setDraft] = useState(profile);
  const [budget, setBudget] = useState(String(profile.budget));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const node = dialog.current!;
    const overflow = document.body.style.overflow;
    node.showModal();
    document.body.style.overflow = "hidden";
    return () => {
      node.close();
      document.body.style.overflow = overflow;
    };
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const settings = { ...draft, budget: Number(budget), address: draft.address?.trim() ?? "" };
      if (mode === "profile") {
        const updated = await api<Profile>("profile", "PATCH", settings, token);
        changed(token, updated, guest);
      } else {
        const credentials = { email: form.get("email"), password: form.get("password") };
        const body = mode === "signup" ? { ...credentials, profile: settings } : credentials;
        const auth = await api<{ token: string }>(mode, "POST", body);
        const updated = await api<Profile>("profile", "GET", undefined, auth.token);
        changed(auth.token, updated, false);
      }
      close();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Please try again.");
    } finally {
      setBusy(false);
    }
  }

  function move(update: Partial<Profile>) {
    // Coordinates for the previous delivery address are no longer valid.
    setDraft({ ...draft, ...update, lat: undefined, lng: undefined });
  }

  return (
    <dialog ref={dialog} className={s.dialog} aria-labelledby="account-heading"
      onCancel={e => { e.preventDefault(); if (!busy) close(); }}
      onClick={e => { if (e.target === e.currentTarget && !busy) close(); }}>
      <section className={s.panel}>
        <header className={s.header}>
          <h2 id="account-heading">{guest ? "Guest account" : "Your preferences"}</h2>
          <button className={s.close} aria-label="Close account" disabled={busy} onClick={close}>
            <X size={19} />
          </button>
        </header>
        {guest && (
          <div role="group" aria-label="Account options" className={s.tabs}>
            {(Object.keys(tabs) as Mode[]).map(key => (
              <button key={key} disabled={busy} aria-pressed={mode === key}
                onClick={() => { setMode(key); setError(""); }}>{tabs[key]}</button>
            ))}
          </div>
        )}
        <form onSubmit={submit}>
          <fieldset className={s.body} disabled={busy}>
            {mode !== "profile" && (
              <div className={s.credentials} key={mode}>
                <p>{mode === "login" ? "Sign in to access your saved preferences and cart."
                  : "Create an account with these preferences. Your guest cart stays separate."}</p>
                <label>Email<input type="email" name="email" autoComplete="username" required maxLength={254} /></label>
                <label>Password<input type="password" name="password" minLength={8} maxLength={256}
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  placeholder="At least 8 characters" required /></label>
              </div>
            )}
            {mode !== "login" && (
              <>
                <div className={s.row}>
                  <label>City
                    <span className={s.select}>
                      <select value={draft.city} onChange={e => move({ city: e.target.value })}>
                        {cities.map(city => <option key={city}>{city}</option>)}
                      </select>
                      <ChevronDown size={15} aria-hidden />
                    </span>
                  </label>
                  <label>Budget (₹)
                    <input type="number" min={1} step={1} required value={budget}
                      onChange={e => setBudget(e.target.value)} />
                  </label>
                </div>
                <label>Delivery address
                  <span className={s.address}>
                    <MapPin size={16} aria-hidden />
                    <input autoComplete="street-address" maxLength={500} placeholder="Street, building, flat"
                      value={draft.address ?? ""} onChange={e => move({ address: e.target.value })} />
                  </span>
                </label>
                <label>Diet
                  <span className={s.select}>
                    <select value={draft.diet}
                      onChange={e => setDraft({ ...draft, diet: e.target.value as Profile["diet"] })}>
                      <option value="nonveg">All foods, including non-veg</option>
                      <option value="veg">Vegetarian</option>
                      <option value="eggetarian">Vegetarian + eggs</option>
                      <option value="jain">Jain</option>
                    </select>
                    <ChevronDown size={15} aria-hidden />
                  </span>
                </label>
                <fieldset className={s.allergies}>
                  <legend>Allergens to avoid</legend>
                  <div>
                    {allergens.map(name => {
                      const active = draft.allergens.includes(name);
                      return (
                        <button key={name} type="button" aria-pressed={active}
                          onClick={() => setDraft({ ...draft, allergens: active
                            ? draft.allergens.filter(a => a !== name) : [...draft.allergens, name] })}>
                          {active && <Check size={14} aria-hidden />}
                          {name === "tree_nut" ? "Tree nuts" : name[0].toUpperCase() + name.slice(1)}
                        </button>
                      );
                    })}
                  </div>
                  <p>We filter by listed allergens. Check with the restaurant about cross-contact.</p>
                </fieldset>
              </>
            )}
          </fieldset>
          {error && <p className={s.error} role="alert">{error}</p>}
          <footer className={s.footer}>
            {!guest && <button type="button" disabled={busy}
              onClick={() => { sessionStorage.clear(); window.location.reload(); }}>
              <LogOut size={16} aria-hidden /> Sign out
            </button>}
            <button type="submit" disabled={busy}>
              {busy ? "Please wait…" : mode === "profile" ? "Save preferences" :
                mode === "login" ? "Sign in" : "Create account"}
            </button>
          </footer>
        </form>
      </section>
    </dialog>
  );
}
