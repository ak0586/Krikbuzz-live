"use client";

import { useId, useState } from "react";

interface PasswordInputProps {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete: "current-password" | "new-password";
  minLength?: number;
  required?: boolean;
  showStrength?: boolean;
  showRequirements?: boolean;
}

interface RequirementCheck {
  label: string;
  met: boolean;
}

function getRequirements(password: string): RequirementCheck[] {
  return [
    { label: "At least 8 characters", met: password.length >= 8 },
    { label: "Uppercase letter (A–Z)", met: /[A-Z]/.test(password) },
    { label: "Lowercase letter (a–z)", met: /[a-z]/.test(password) },
    { label: "Number (0–9)", met: /\d/.test(password) },
    { label: "Special character (!@#$…)", met: /[^A-Za-z0-9]/.test(password) },
  ];
}

function getStrength(password: string): {
  score: number;
  label: string;
  barClass: string;
  textClass: string;
} {
  if (!password) {
    return { score: 0, label: "", barClass: "bg-slate-200", textClass: "text-slate-500" };
  }
  const checks = getRequirements(password);
  const metCount = checks.filter((c) => c.met).length;
  const longBonus = password.length >= 12 ? 1 : 0;
  const raw = Math.min(4, Math.max(1, metCount - (password.length < 8 ? 2 : 0) + (longBonus && metCount >= 4 ? 1 : 0)));

  if (password.length < 8 || raw <= 1) {
    return { score: 1, label: "Weak", barClass: "bg-rose-600", textClass: "text-rose-700" };
  }
  if (raw === 2) {
    return { score: 2, label: "Fair", barClass: "bg-amber-500", textClass: "text-amber-700" };
  }
  if (raw === 3) {
    return { score: 3, label: "Good", barClass: "bg-teal-600", textClass: "text-teal-800" };
  }
  return { score: 4, label: "Strong", barClass: "bg-emerald-600", textClass: "text-emerald-800" };
}

export function PasswordInput({
  id,
  label,
  value,
  onChange,
  autoComplete,
  minLength,
  required = true,
  showStrength = false,
  showRequirements = false,
}: PasswordInputProps) {
  const [visible, setVisible] = useState(false);
  const [showInfo, setShowInfo] = useState(false);
  const infoId = useId();
  const requirements = getRequirements(value);
  const strength = getStrength(value);

  return (
    <div>
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={id} className="block text-sm font-medium text-slate-800">
          {label}
        </label>
        {showRequirements && (
          <button
            type="button"
            onClick={() => setShowInfo((prev) => !prev)}
            aria-expanded={showInfo}
            aria-controls={infoId}
            aria-label="Password requirements"
            title="Password requirements"
            className="inline-flex h-5 w-5 items-center justify-center rounded-full text-slate-500 transition hover:bg-slate-100 hover:text-emerald-800"
          >
            <svg
              className="h-4 w-4"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <circle cx="12" cy="12" r="10" />
              <line x1="12" y1="16" x2="12" y2="12" />
              <line x1="12" y1="8" x2="12.01" y2="8" />
            </svg>
          </button>
        )}
      </div>

      {showRequirements && showInfo && (
        <div
          id={infoId}
          role="region"
          aria-label="Password requirements"
          className="mt-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700"
        >
          <p className="font-semibold text-slate-900">Password requirements</p>
          <ul className="mt-1.5 space-y-1">
            {requirements.map((req) => (
              <li key={req.label} className="flex items-center gap-2">
                <span
                  aria-hidden="true"
                  className={`inline-block h-1.5 w-1.5 shrink-0 rounded-full ${
                    req.met ? "bg-emerald-600" : "bg-slate-300"
                  }`}
                />
                <span className={req.met ? "font-medium text-emerald-800" : "text-slate-600"}>
                  {req.label}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="relative mt-1">
        <input
          id={id}
          type={visible ? "text" : "password"}
          required={required}
          minLength={minLength}
          autoComplete={autoComplete}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="w-full rounded-lg border border-slate-300 bg-white py-2 pl-3 pr-10 text-sm text-slate-900"
        />
        <button
          type="button"
          onClick={() => setVisible((prev) => !prev)}
          aria-label={visible ? "Hide password" : "Show password"}
          aria-pressed={visible}
          className="absolute inset-y-0 right-0 flex items-center px-3 text-slate-500 transition hover:text-slate-800"
        >
          {visible ? (
            <svg
              className="h-4 w-4"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94" />
              <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19" />
              <line x1="1" y1="1" x2="23" y2="23" />
              <path d="M14.12 14.12a3 3 0 1 1-4.24-4.24" />
            </svg>
          ) : (
            <svg
              className="h-4 w-4"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
              <circle cx="12" cy="12" r="3" />
            </svg>
          )}
        </button>
      </div>

      {showStrength && value.length > 0 && (
        <div className="mt-2" aria-live="polite">
          <div className="flex gap-1" aria-hidden="true">
            {[1, 2, 3, 4].map((step) => (
              <span
                key={step}
                className={`h-1.5 flex-1 rounded-full transition-colors ${
                  step <= strength.score ? strength.barClass : "bg-slate-200"
                }`}
              />
            ))}
          </div>
          <p className={`mt-1 text-xs font-medium ${strength.textClass}`}>
            Password strength: {strength.label}
          </p>
        </div>
      )}
    </div>
  );
}
