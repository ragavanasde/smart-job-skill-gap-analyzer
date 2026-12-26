import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "../contexts/AuthContext";
import PageLoading from "./PageLoading";

export default function ProtectedRoute({ role }: { role?: "admin" | "user" }) {
    const { user, ready } = useAuth();
    const location = useLocation();

    if (!ready) return <PageLoading label="Restoring your secure session" />;
    if (!user) return <Navigate to="/login" replace state={{ from: location }} />;
    if (role && user.role !== role) {
        return <Navigate to={user.role === "admin" ? "/admin" : "/"} replace />;
    }
    return <Outlet />;
}
