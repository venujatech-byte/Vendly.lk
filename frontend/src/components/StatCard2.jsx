import { ScrollReveal } from "./Motion";
// Styles for the compact statistic cards used on the Orders page.
import "./StatCard2.css";

// This compact card uses props so the same layout can show many statistics.
function StatCard2({ label, value, icon: Icon, tone = "blue", onClick, isActive = false, position = 0 }) {
  return (
    <ScrollReveal as="article" position={1 + position * 0.65}
      className={`stat-card2 stat-card2--${tone} ${isActive ? "stat-card2--active" : ""}`}
      onClick={onClick}
      role={onClick ? "button" : undefined}
      tabIndex={onClick ? 0 : undefined}
      aria-pressed={onClick ? isActive : undefined}
      onKeyDown={(event) => {
        if (onClick && (event.key === "Enter" || event.key === " ")) {
          event.preventDefault();
          onClick();
        }
      }}
    >
      {/* Reduced compact icon squircle */}
      <div className="stat-card2__icon">
        <Icon size={16} strokeWidth={2.4} aria-hidden="true" />
      </div>

      {/* Statistic label and value */}
      <div className="stat-card2__content">
        <span className="stat-card2__label">{label}</span>
        <strong className="stat-card2__value">{value}</strong>
      </div>
    </ScrollReveal>
  );
}

export default StatCard2;
