"use client";

import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";

function urlBase64ToUint8Array(base64String: string): Uint8Array {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; i += 1) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

export function PushToggle() {
  const { token, user } = useAuth();
  const [supported, setSupported] = useState(false);
  const [enabledOnServer, setEnabledOnServer] = useState(false);
  const [publicKey, setPublicKey] = useState("");
  const [subscribed, setSubscribed] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (
      typeof window === "undefined" ||
      !("serviceWorker" in navigator) ||
      !("PushManager" in window) ||
      !("Notification" in window)
    ) {
      return;
    }
    setSupported(true);

    let active = true;
    fetch("/api/push/public-key", { cache: "no-store" })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { publicKey?: string; enabled?: boolean } | null) => {
        if (!active || !data) return;
        setEnabledOnServer(Boolean(data.enabled && data.publicKey));
        setPublicKey(data.publicKey ?? "");
      })
      .catch(() => {});

    navigator.serviceWorker.ready
      .then((reg) => reg.pushManager.getSubscription())
      .then((sub) => {
        if (active) setSubscribed(Boolean(sub));
      })
      .catch(() => {});

    return () => {
      active = false;
    };
  }, []);

  if (!user || !supported || !enabledOnServer || !token) {
    return null;
  }

  async function handleToggle() {
    if (busy || !token) return;
    setBusy(true);
    try {
      const reg = await navigator.serviceWorker.ready;
      const existing = await reg.pushManager.getSubscription();
      if (existing) {
        await fetch("/api/push/subscribe", {
          method: "DELETE",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({ endpoint: existing.endpoint, keys: {} }),
        });
        await existing.unsubscribe();
        setSubscribed(false);
        return;
      }

      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        return;
      }

      const keyBytes = urlBase64ToUint8Array(publicKey);
      const sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: keyBytes as BufferSource,
      });
      const json = sub.toJSON();
      const res = await fetch("/api/push/subscribe", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          endpoint: sub.endpoint,
          keys: json.keys ?? {},
        }),
      });
      if (res.ok) {
        setSubscribed(true);
      }
    } catch {
      // keep UI quiet if push permission or network fails
    } finally {
      setBusy(false);
    }
  }

  return (
    <button
      type="button"
      onClick={() => void handleToggle()}
      disabled={busy}
      aria-pressed={subscribed}
      title={subscribed ? "Disable wicket push alerts" : "Enable wicket push alerts"}
      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold transition disabled:opacity-50 ${
        subscribed
          ? "border-emerald-300 bg-emerald-400/20 text-emerald-100"
          : "border-white/25 bg-white/5 text-emerald-100 hover:bg-white/15"
      }`}
    >
      {busy ? "…" : subscribed ? "Alerts on" : "Wicket alerts"}
    </button>
  );
}
