import { m } from "motion/react";
import logo from "../assets/Vendlylogofinal.png";
import { useMotionEnabled } from "./Motion";
import "./PageLoader.css";

export default function PageLoader({ label = "Loading…", fullScreen = false, onRetry }) {
  const animate = useMotionEnabled() && !onRetry;
  return (
    <div className={`vendly-loader${fullScreen ? " vendly-loader--full" : ""}`}>
      <div className="vendly-loader__mark" aria-hidden="true">
        {animate && (
          <m.svg viewBox="0 0 104 104" animate={{ rotate: 360 }}
            transition={{ duration: 2.4, ease: "linear", repeat: Infinity }}>
            <circle cx="52" cy="52" r="49" stroke="currentColor" strokeOpacity="0.12" />
            <circle cx="52" cy="52" r="49" stroke="currentColor" strokeDasharray="76 232" />
            <circle cx="52" cy="52" r="49" stroke="#25c6ed" strokeDasharray="28 280" strokeDashoffset="-154" />
          </m.svg>
        )}
        <m.div className="vendly-loader__tile"
          animate={animate ? { scale: [1, 1.06, 1] } : { scale: 1 }}
          transition={animate ? { duration: 2.4, ease: "easeInOut", repeat: Infinity } : { duration: 0 }}>
          <img src={logo} alt="" width="45" height="45" />
        </m.div>
      </div>
      <strong>Vendly<span>.lk</span></strong>
      <span role={onRetry ? "alert" : "status"}>{label}</span>
      {onRetry && <button type="button" onClick={onRetry}>Try again</button>}
    </div>
  );
}
