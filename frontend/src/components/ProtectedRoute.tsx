import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "@clerk/clerk-react";

interface ProtectedRouteProps {
    children: React.ReactNode;
}

const ProtectedRoute = ({ children }: ProtectedRouteProps) => {
    const { isLoaded, isSignedIn } = useAuth();
    const location = useLocation();

    // Wait for Clerk to finish loading auth state
    if (!isLoaded) {
        return null;
    }

    // If user is not signed in, redirect to auth page
    if (!isSignedIn) {
        return <Navigate to="/auth" replace state={{ from: location }} />;
    }

    // User is signed in, render protected content
    return <>{children}</>;
};

export default ProtectedRoute;
