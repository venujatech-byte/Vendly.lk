// React state and effect hooks manage the sidebar and colour theme.
import ProtectedRoute from "./components/ProtectedRoute.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import { lazy, Suspense, useEffect, useLayoutEffect, useState } from "react";
import { matchPath, Navigate, Route, Routes, useLocation } from "react-router-dom";
import vendlyLogo from "./assets/react.png";

// Shared layout components and the individual dashboard pages.
import "./App.css";
import "./MotionPreferences.css";
import BusinessAssistant from "./components/BusinessAssistant.jsx";
import Header from "./components/Header.jsx";
import Sidebar from "./components/Sidebar.jsx";
import ProfileModal from "./components/ProfileModal.jsx";
import SettingsModal from "./components/SettingsModal.jsx";
import { useAuth } from "./context/authContextValue.js";
const AnalyticsPage = lazy(() => import("./pages/AnalyticsPage.jsx"));
const CouriersPage = lazy(() => import("./pages/CouriersPage.jsx"));
const CustomersPage = lazy(() => import("./pages/CustomersPage.jsx"));
const ChatAnalyticsPage = lazy(() => import("./pages/ChatAnalyticsPage.jsx"));
const MessagesPage = lazy(() => import("./pages/MessagesPage.jsx"));
const InventoryPage = lazy(() => import("./pages/InventoryPage.jsx"));
const OrdersPage = lazy(() => import("./pages/OrdersPage.jsx"));
const OverviewPage = lazy(() => import("./pages/OverviewPage.jsx"));
const BusinessSetupPage = lazy(() => import("./pages/BusinessSetupPage.jsx"));
const CustomerAuthGate = lazy(() => import("./pages/CustomerAuthGate.jsx"));
const WhatsAppPaymentPage = lazy(() => import("./pages/WhatsAppPaymentPage.jsx"));
const JoinInvitePage = lazy(() => import("./pages/JoinInvitePage.jsx"));
const PlatformAdminPage = lazy(() => import("./pages/PlatformAdminPage.jsx"));

// Choose a starting theme from local storage or the user's device preference.
function getInitialTheme() {
  const savedTheme = localStorage.getItem("vendly-theme");

  if (savedTheme === "light" || savedTheme === "dark") {
    return savedTheme;
  }

  const deviceUsesDarkMode = window.matchMedia(
    "(prefers-color-scheme: dark)",
  ).matches;

  if (deviceUsesDarkMode === true) {
    return "dark";
  }

  return "light";
}

// Motion is a device preference, just like the colour theme. Respect the
// operating system on first use, then remember the seller's explicit choice.
function getInitialAnimationPreference() {
  const savedPreference = localStorage.getItem("vendly-animations-enabled");

  if (savedPreference === "true") return true;
  if (savedPreference === "false") return false;

  return !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function AppLoadingScreen({
  message = "Preparing your workspace...",
  errorMessage = "",
  onRetry,
}) {
  return (
    <main
      className={`app-loading${errorMessage ? " app-loading--error" : ""}`}
      aria-label={errorMessage ? "Vendly connection error" : "Loading Vendly"}
      aria-live="polite"
    >
      <div className="app-loading__content">
        <div className="app-loading__logo">
          <span><img className="sidebar__logo-image" src={vendlyLogo} alt="Vendly.lk"/></span>
        </div>

        <h1>Vendly.lk</h1>
        <p>{errorMessage || message}</p>

        {!errorMessage && (
          <>
            <div className="app-loading__progress">
              <span />
            </div>

            <div className="app-loading__dots" aria-hidden="true">
              <i />
              <i />
              <i />
            </div>
          </>
        )}

        {errorMessage && (
          <button className="app-loading__retry" type="button" onClick={onRetry}>
            Try again
          </button>
        )}
      </div>
    </main>
  );
}

function App() {  
  const {
    user,
    isAuthLoading,
    accountError,
    authenticationError,
    refreshSellerProfile,
  } = useAuth();
  const location = useLocation();
  // Application-wide UI state shared by the sidebar and header.
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [theme, setTheme] = useState(getInitialTheme);
  const [animationsEnabled, setAnimationsEnabled] = useState(
    getInitialAnimationPreference,
  );
  const [isAssistantOpen, setIsAssistantOpen] = useState(false);
  const [isProfileModalOpen, setIsProfileModalOpen] = useState(false);
  const [settingsSection, setSettingsSection] = useState("general");
  const [isSettingsModalOpen, setIsSettingsModalOpen] = useState(false);

  function openSettings(section = "general") {
    setSettingsSection(section);
    setIsSettingsModalOpen(true);
  }

  // Apply the selected theme to the HTML element and remember the choice.
  useEffect(() => {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("vendly-theme", theme);
}, [theme]);

  // A document-level flag lets every dashboard page and shared component use
  // one motion preference without duplicating React state in each page.
  useLayoutEffect(() => {
    document.documentElement.dataset.animations = animationsEnabled
      ? "enabled"
      : "disabled";
    localStorage.setItem(
      "vendly-animations-enabled",
      String(animationsEnabled),
    );
  }, [animationsEnabled]);

  // PayHere redirects back without a trusted payment result. Reopen Billing so
  // the dashboard can display the status recorded by the signed backend callback.
  useEffect(() => {
    const currentUrl = new URL(window.location.href);
    if (!currentUrl.searchParams.has("billing")) return;

    setSettingsSection("billing");
    setIsSettingsModalOpen(true);
    currentUrl.searchParams.delete("billing");
    window.history.replaceState({}, "", `${currentUrl.pathname}${currentUrl.search}${currentUrl.hash}`);
  }, []);

  // Assistant settings commands open the same trusted settings modal as the
  // header and profile controls, preserving its permission checks.
  useEffect(() => {
    function handleAssistantSettings(event) {
      setSettingsSection(event.detail?.section || "general");
      setIsSettingsModalOpen(true);
    }

    window.addEventListener("vendly:open-settings", handleAssistantSettings);
    return () => window.removeEventListener("vendly:open-settings", handleAssistantSettings);
  }, []);

  // A Business Assistant theme request uses the same state as the header toggle.
  useEffect(() => {
    function handleAssistantTheme(event) {
      const requestedTheme = event.detail?.theme;
      if (requestedTheme === "light" || requestedTheme === "dark") {
        setTheme(requestedTheme);
      }
    }

    window.addEventListener("vendly:set-theme", handleAssistantTheme);
    return () => window.removeEventListener("vendly:set-theme", handleAssistantTheme);
  }, []);

  // Expand or collapse the left sidebar.
  function toggleSidebar() {
    setIsSidebarCollapsed((currentValue) => !currentValue);
  }

  // Change between the light and dark themes.
  function toggleTheme() {
  setTheme((currentTheme) => {
    if (currentTheme === "light") {
      return "dark";
    }

    return "light";
  });
}

  const isStorefrontRoute =
    location.pathname.startsWith("/s/") ||
    location.pathname.startsWith("/p/");
  const isPlatformAdminRoute = location.pathname.startsWith("/admin");
  const isWhatsAppPaymentRoute = matchPath("/s/:storeCode/payment", location.pathname);
  const startupError =
    authenticationError ||
    (
      user &&
      !isStorefrontRoute &&
      !isPlatformAdminRoute &&
      location.pathname !== "/login" &&
      accountError
    );

  if (isAuthLoading && !isWhatsAppPaymentRoute) {
    return (
      <AppLoadingScreen
        message={
          user
            ? "Connecting to your Vendly workspace..."
            : "Checking your secure session..."
        }
      />
    );
  }

  if (startupError && !isWhatsAppPaymentRoute) {
    return (
      <AppLoadingScreen
        errorMessage={
          authenticationError
            ? "Firebase authentication could not be reached."
            : "The Vendly backend could not be reached."
        }
        onRetry={
          authenticationError
            ? () => window.location.reload()
            : refreshSellerProfile
        }
      />
    );
  }

  return (
  <Suspense
  fallback={<AppLoadingScreen />}
>



  
  <Routes>
    {/* Login remains publicly accessible. */}
    <Route
      path="/login"
      element={<LoginPage />}
    />

    {/* Staff invite joining onboarding */}
    <Route
      path="/join"
      element={<JoinInvitePage />}
    />

    <Route
      path="/s/:storeCode"
      element={<CustomerAuthGate linkType="store" />}
    />

    {/* The private payment link carries its own authorization. */}
    <Route path="/s/:storeCode/payment" element={<WhatsAppPaymentPage key={location.hash} />} />

    <Route
      path="/stores/:storeCode"
      element={<CustomerAuthGate linkType="store" />}
    />

    <Route
      path="/p/:productCode"
      element={<CustomerAuthGate linkType="product" />}
    />

    {/* Google users enter their business name after their first login. */}
    <Route
      path="/setup-business"
      element={
        <ProtectedRoute requireSellerProfile={false}>
          <BusinessSetupPage />
        </ProtectedRoute>
      }
    />

    {/* Vendly team view. The API independently verifies platform-admin access. */}
    <Route
      path="/admin"
      element={
        <ProtectedRoute requireSellerProfile={false}>
          <PlatformAdminPage />
        </ProtectedRoute>
      }
    />

    {/* Every dashboard route requires authentication. */}
    <Route
      path="/*"
      element={
        <ProtectedRoute>
          <div className="app">
            <Sidebar
              isCollapsed={isSidebarCollapsed}
              onOpenProfile={() => setIsProfileModalOpen(true)}
              onOpenSettings={openSettings}
            />

            <div className="app__content">
              <Routes>
                <Route
                  path="/"
                  element={
                    <>
                      <Header
                        title="Overview"
                        theme={theme}
                        onToggleTheme={toggleTheme}
                        onOpenProfile={() => setIsProfileModalOpen(true)}
                        onOpenSettings={openSettings}
                        isSidebarCollapsed={isSidebarCollapsed}
                        onToggleSidebar={toggleSidebar}
                      />

                      <OverviewPage />
                    </>
                  }
                />

                <Route
                  path="/orders"
                  element={
                    <ProtectedRoute permission="orders:read">
                      <Header
                        title="Orders"
                        theme={theme}
                        onToggleTheme={toggleTheme}
                        onOpenProfile={() => setIsProfileModalOpen(true)}
                        onOpenSettings={openSettings}
                        isSidebarCollapsed={isSidebarCollapsed}
                        onToggleSidebar={toggleSidebar}
                      />

                      <OrdersPage />
                    </ProtectedRoute>
                  }
                />

                <Route
                  path="/inventory"
                  element={
                    <ProtectedRoute permission="inventory:read">
                      <Header
                        title="Inventory"
                        theme={theme}
                        onToggleTheme={toggleTheme}
                        onOpenProfile={() => setIsProfileModalOpen(true)}
                        onOpenSettings={openSettings}
                        isSidebarCollapsed={isSidebarCollapsed}
                        onToggleSidebar={toggleSidebar}
                      />

                      <InventoryPage />
                    </ProtectedRoute>
                  }
                />

                <Route
                  path="/couriers"
                  element={
                    <ProtectedRoute permission="couriers:read">
                      <Header
                        title="Couriers"
                        theme={theme}
                        onToggleTheme={toggleTheme}
                        onOpenProfile={() => setIsProfileModalOpen(true)}
                        onOpenSettings={openSettings}
                        isSidebarCollapsed={isSidebarCollapsed}
                        onToggleSidebar={toggleSidebar}
                      />

                      <CouriersPage />
                    </ProtectedRoute>
                  }
                />

                <Route
                  path="/customers"
                  element={
                    <ProtectedRoute permission="customers:read">
                      <Header
                        title="Customers"
                        theme={theme}
                        onToggleTheme={toggleTheme}
                        onOpenProfile={() => setIsProfileModalOpen(true)}
                        onOpenSettings={openSettings}
                        isSidebarCollapsed={isSidebarCollapsed}
                        onToggleSidebar={toggleSidebar}
                      />

                      <CustomersPage />
                    </ProtectedRoute>
                  }
                />

                <Route
                  path="/messages"
                  element={
                    <ProtectedRoute permission="customers:read">
                      <Header
                        title="Messages"
                        theme={theme}
                        onToggleTheme={toggleTheme}
                        onOpenProfile={() => setIsProfileModalOpen(true)}
                        onOpenSettings={openSettings}
                        isSidebarCollapsed={isSidebarCollapsed}
                        onToggleSidebar={toggleSidebar}
                      />

                      <MessagesPage />
                    </ProtectedRoute>
                  }
                />

                <Route
                  path="/chat-analytics"
                  element={
                    <ProtectedRoute permission="customers:read">
                      <Header
                        title="AI Chatbot Analytics"
                        theme={theme}
                        onToggleTheme={toggleTheme}
                        onOpenProfile={() => setIsProfileModalOpen(true)}
                        onOpenSettings={openSettings}
                        isSidebarCollapsed={isSidebarCollapsed}
                        onToggleSidebar={toggleSidebar}
                      />

                      <ChatAnalyticsPage />
                    </ProtectedRoute>
                  }
                />

                <Route
                  path="/analytics"
                  element={
                    <ProtectedRoute permission="analytics:read">
                      <Header
                        title="Analytics"
                        theme={theme}
                        onToggleTheme={toggleTheme}
                        onOpenProfile={() => setIsProfileModalOpen(true)}
                        onOpenSettings={openSettings}
                        isSidebarCollapsed={isSidebarCollapsed}
                        onToggleSidebar={toggleSidebar}
                      />

                      <AnalyticsPage />
                    </ProtectedRoute>
                  }
                />

                {/* Unknown dashboard links return to Overview. */}
                <Route
                  path="*"
                  element={<Navigate to="/" replace />}
                />
              </Routes>
            </div>
            <BusinessAssistant
              isOpen={isAssistantOpen}
              onToggle={() => setIsAssistantOpen((current) => !current)}
              onClose={() => setIsAssistantOpen(false)}
            />
            <ProfileModal
              isOpen={isProfileModalOpen}
              onClose={() => setIsProfileModalOpen(false)}
              user={user}
            />
            <SettingsModal
              isOpen={isSettingsModalOpen}
              initialSection={settingsSection}
              onClose={() => setIsSettingsModalOpen(false)}
              onOpenProfile={() => {
                setIsSettingsModalOpen(false);
                setIsProfileModalOpen(true);
              }}
              theme={theme}
              onToggleTheme={toggleTheme}
              animationsEnabled={animationsEnabled}
              onToggleAnimations={() =>
                setAnimationsEnabled((currentValue) => !currentValue)
              }
            />
          </div>
        </ProtectedRoute>
      }
    />
  </Routes>
  </Suspense>
);
}

export default App;
