import { Reveal } from "./Motion";
import { hasPermission } from "../utils/permissions";
import "./Sidebar.css";
import vendlyLogo from "../assets/vendly-logo.png";
import vendlyCollapsedLogo from "../assets/Vendlylogofinal.png";
import { NavLink } from "react-router-dom";
import { useAuth } from "../context/authContextValue";
import { useEffect, useRef, useState } from "react";
import { logoutUser } from "../services/authService";

// Icons paired with sidebar links and footer actions.
import {
  LayoutDashboard,
  ClipboardList,
  Truck,
  Users,
  ChartNoAxesCombined,
  Box,
  ChevronRight,
  Store,
  CreditCard,
  LogOut,
  Settings,
  Sparkles,
  UserRound,
  UsersRound,
  MessageSquare,
} from "lucide-react";

// Central list of sidebar pages; map() below turns each item into a link.
const navigationItems = [
  { label: "Overview", path: "/", icon: LayoutDashboard },
  { label: "Orders", path: "/orders", icon: ClipboardList, permission: "orders:read" },
  { label: "Inventory", path: "/inventory", icon: Box, permission: "inventory:read" },
  { label: "Couriers", path: "/couriers", icon: Truck, permission: "couriers:read" },
  { label: "Customers", path: "/customers", icon: Users, permission: "customers:read" },
  { label: "Messages", path: "/messages", icon: MessageSquare, permission: "customers:read" },
  { label: "Analytics", path: "/analytics", icon: ChartNoAxesCombined, permission: "analytics:read" },
];

function readableRole(role = "viewer") {
  return role.split("_").map((word) => word[0].toUpperCase() + word.slice(1)).join(" ");
}

function Sidebar({ isCollapsed, onOpenProfile, onOpenSettings }) {
  const { sellerProfile, membership } = useAuth();
  const chatOnly = !hasPermission(membership, "analytics:read") && hasPermission(membership, "customers:read");
  const businessName = sellerProfile?.businessName ?? "Your Business";
  const [isProfileMenuOpen, setIsProfileMenuOpen] = useState(false);
  const profileMenuReference = useRef(null);

  useEffect(() => {
    function closeProfileMenu(event) {
      if (!profileMenuReference.current?.contains(event.target)) {
        setIsProfileMenuOpen(false);
      }
    }
    document.addEventListener("pointerdown", closeProfileMenu);
    return () => document.removeEventListener("pointerdown", closeProfileMenu);
  }, []);

  function openSettings(section) {
    setIsProfileMenuOpen(false);
    onOpenSettings(section);
  }

  return (
    <aside id="sidebar-navigation" className={`sidebar ${isCollapsed ? "sidebar--collapsed" : ""}`} >
      {/* Brand logo and dashboard subtitle matching customer storefront style */}
      <Reveal effect="fade" className="sidebar__top">
        <div className="sidebar__logo">
          <img
            className="sidebar__logo-image"
            src={isCollapsed ? vendlyCollapsedLogo : vendlyLogo}
            alt="Vendly.lk"
          />
        </div>
        <small className="sidebar__subtitle">Seller Dashboard</small>
      </Reveal>
      {/* Main navigation links. NavLink reports which route is active. */}
      <Reveal as="nav" effect="sidebar" position={1} className="sidebar__navigation">
        {navigationItems.map((item) => {
          const openChat = item.path === "/analytics" && chatOnly;
          if (!openChat && !hasPermission(membership, item.permission)) return null;
          // Store the selected icon component in a capitalized variable for JSX.
          const Icon = item.icon;

          return (
 <NavLink
  className={({ isActive }) =>
    `sidebar__link ${isActive ? "sidebar__link--active" : ""}`
  }
  end={item.path === "/"}
  key={item.path}
  to={openChat ? "/analytics?view=chatbot" : item.path}
  title={isCollapsed ? item.label : undefined}
>
              <Icon size={20} strokeWidth={2.4} />
              <span className="sidebar__label">{item.label}</span>
            </NavLink>
          );
        })}
      </Reveal>

     {/* Keep the business switcher anchored at the bottom of the sidebar. */}
     <Reveal effect="fade" position={3} className="sidebar__footer" ref={profileMenuReference}>
  {isProfileMenuOpen && (
    <Reveal effect="menu" className="sidebar__profile-menu" role="menu">
      <button type="button" onClick={() => { setIsProfileMenuOpen(false); onOpenProfile(); }} role="menuitem"><UserRound size={16} />My Profile</button>
      <button type="button" onClick={() => openSettings("staff")} role="menuitem"><UsersRound size={16} />Staff & permissions</button>
      <button type="button" onClick={() => openSettings("plan")} role="menuitem"><Sparkles size={16} />Current plan</button>
      <button type="button" onClick={() => openSettings("billing")} role="menuitem"><CreditCard size={16} />Billing</button>
      <button type="button" onClick={() => openSettings("general")} role="menuitem"><Settings size={16} />All settings</button>
      <button className="sidebar__profile-menu-danger" type="button" onClick={logoutUser} role="menuitem"><LogOut size={16} />Log out</button>
    </Reveal>
  )}
  <button
    className="sidebar__business"
    type="button"
    onClick={() => setIsProfileMenuOpen((current) => !current)}
    title={isCollapsed ? businessName : undefined}
    aria-haspopup="menu"
    aria-expanded={isProfileMenuOpen}
  >
    <span className="sidebar__business-icon">
      <Store size={18} aria-hidden="true" />
    </span>

    <span className="sidebar__business-details sidebar__label">
      <strong>{businessName}</strong>
      <small>{readableRole(membership?.role)}</small>
    </span>

    <ChevronRight
      className={`sidebar__business-arrow ${isProfileMenuOpen ? "is-open" : ""}`}
      size={16}
      aria-hidden="true"
    />
  </button>
</Reveal>
    </aside>
  );
}

export default Sidebar;
