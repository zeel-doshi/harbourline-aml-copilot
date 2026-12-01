import type { ReactNode } from "react";
import { readable } from "./api";

export function Brand() {
  return <div className="brand"><span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
    <span><strong>Harbourline</strong><small>AML EVIDENCE CONSOLE</small></span>
  </div>;
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: string }) {
  return <span className={`badge ${tone}`}>{children}</span>;
}

export function Status({ value }: { value: string }) {
  const tones: Record<string, string> = {
    assigned: "cyan", close: "mint", escalate: "amber", deterministic: "neutral",
    accepted: "mint", fallback: "amber", pass: "mint", reject: "amber", approve: "mint",
    qa_pending: "amber", qa_completed: "mint",
  };
  return <Badge tone={tones[value]}>{readable(value)}</Badge>;
}

export function PageTitle({ section, title, children, right }: {
  section: string; title: string; children?: ReactNode; right?: ReactNode;
}) {
  return <div className="page-title">
    <div><div className="eyebrow">{section}</div><h1>{title}</h1>{children && <p>{children}</p>}</div>
    {right && <div className="page-right">{right}</div>}
  </div>;
}

export function Stats({ cards }: { cards: { label: string; value: ReactNode; hint?: string; tone?: string }[] }) {
  return <div className="stats-grid">{cards.map((card) => <div className="stat panel" key={card.label}>
    <div className="eyebrow">{card.label}</div><strong className={card.tone}>{card.value}</strong>
    {card.hint && <small>{card.hint}</small>}
  </div>)}</div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function ErrorMessage({ message }: { message: string }) {
  return message ? <p role="alert" className="notice error">{message}</p> : null;
}
