import {
  Navigate,
  useLocation,
} from "react-router-dom";

import { useAuth } from "../context/authContextValue";
import { hasPermission } from "../utils/permissions";

function ProtectedRoute({
  children,
  requireSellerProfile = true,
  permission = null,
}) {
  const {
    isAuthenticated,
    isAuthLoading,
    sellerProfile,
    business,
    account,
    accountError,
    membership,
  } = useAuth();

  const location = useLocation();

  // Wait until Firebase finishes checking the saved login session.
  if (isAuthLoading) {
    return null;
  }

  // Send logged-out users to the login page.
  if (!isAuthenticated) {
    return (
      <Navigate
        to="/login"
        replace
        state={{
          from: location.pathname,
        }}
      />
    );
  }

  // Google users and older accounts complete their business profile once.
  // A business record is the source of truth after login.  sellerProfile is a
  // derived display object and may be rebuilt a moment later on a fresh login.
  if (
    requireSellerProfile
    && account
    && !accountError
    && !sellerProfile
    && !business
  ) {
    return <Navigate to="/setup-business" replace />;
  }

  // Keep staff away from dashboard pages their assigned role cannot access.
  if (permission && !hasPermission(membership, permission)) {
    return <Navigate to="/" replace />;
  }

  // Logged-in users can view the protected page.
  return children;
}

export default ProtectedRoute;
