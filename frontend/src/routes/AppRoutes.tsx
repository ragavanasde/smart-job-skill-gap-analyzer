import { lazy, Suspense } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";

import MainLayout from "../layouts/MainLayout";

import ProtectedRoute from "../components/ProtectedRoute";
import PageLoading from "../components/PageLoading";
const Dashboard = lazy(() => import("../pages/Dashboard"));
const UploadResume = lazy(() => import("../pages/UploadResume"));
const Jobs = lazy(() => import("../pages/Jobs"));
const Roadmap = lazy(() => import("../pages/Roadmap"));
const LearningDashboard = lazy(() => import("../pages/LearningDashboard"));
const Credentials = lazy(() => import("../pages/Credentials"));
const Subscription = lazy(() => import("../pages/Subscription"));
const Privacy = lazy(() => import("../pages/Privacy"));
const CareerGPS = lazy(() => import("../pages/CareerGPS"));
const ResumeHistory = lazy(() => import("../pages/ResumeHistory"));
const Analytics = lazy(() => import("../pages/Analytics"));
const NotFound = lazy(() => import("../pages/NotFound"));
const Login = lazy(() => import("../pages/Login"));
const Register = lazy(() => import("../pages/Register"));
const Profile = lazy(() => import("../pages/Profile"));
const ForgotPassword = lazy(() => import("../pages/ForgotPassword"));
const ResetPassword = lazy(() => import("../pages/ResetPassword"));
const RequestEmailVerification = lazy(() => import("../pages/RequestEmailVerification"));
const VerifyEmail = lazy(() => import("../pages/VerifyEmail"));
const MfaRecovery = lazy(() => import("../pages/MfaRecovery"));
const MfaBootstrap = lazy(() => import("../pages/MfaBootstrap"));
const MfaSettings = lazy(() => import("../pages/MfaSettings"));
const AdminDashboard = lazy(() => import("../pages/AdminDashboard"));
const TargetCompany = lazy(() => import("../pages/TargetCompany"));
const ApplicationTracker = lazy(() => import("../pages/ApplicationTracker"));
const MockInterview = lazy(() => import("../pages/MockInterview"));
const CodingPractice = lazy(() => import("../pages/CodingPractice"));
const ReadinessCard = lazy(() => import("../pages/ReadinessCard"));
const EmployerOrganizations = lazy(() => import("../pages/EmployerOrganizations"));
const EmployerJobs = lazy(() => import("../pages/EmployerJobs"));
const EmployerRecruitment = lazy(() => import("../pages/EmployerRecruitment"));
const RoleCatalog = lazy(() => import("../pages/RoleCatalog"));

export default function AppRoutes() {
    return (
        <BrowserRouter>
            <Suspense fallback={<PageLoading />}><Routes>

                <Route path="/login" element={<Login />} />
                <Route path="/register" element={<Register />} />
                <Route path="/forgot-password" element={<ForgotPassword />} />
                <Route path="/reset-password" element={<ResetPassword />} />
                <Route path="/verify-email" element={<VerifyEmail />} />
                <Route path="/verify-email/request" element={<RequestEmailVerification />} />
                <Route path="/mfa/recovery" element={<MfaRecovery />} />
                <Route path="/mfa/bootstrap" element={<MfaBootstrap />} />
                <Route path="/readiness-card" element={<ReadinessCard />} />
                <Route element={<ProtectedRoute />}>
                <Route element={<MainLayout />}>

                    <Route path="/" element={<Dashboard />} />
                    <Route path="/dashboard" element={<Dashboard />} />

                    <Route path="/upload" element={<UploadResume />} />

                    <Route path="/jobs" element={<Jobs />} />
                    <Route path="/catalog" element={<RoleCatalog />} />
                    <Route path="/companies" element={<TargetCompany />} />
                    <Route path="/applications" element={<ApplicationTracker />} />
                    <Route path="/interviews" element={<MockInterview />} />
                    <Route path="/coding-practice" element={<CodingPractice />} />


                    <Route path="/roadmap" element={<Roadmap />} />
                    <Route path="/learning" element={<LearningDashboard />} />
                    <Route path="/credentials" element={<Credentials />} />
                    <Route path="/subscription" element={<Subscription />} />
                    <Route path="/privacy" element={<Privacy />} />
                    <Route path="/career-gps" element={<CareerGPS />} />

                    <Route path="/history" element={<ResumeHistory />} />

                    <Route path="/analytics" element={<Analytics />} />
                    <Route path="/profile" element={<Profile />} />
                    <Route path="/security/mfa" element={<MfaSettings />} />
                    <Route path="/employer-organizations" element={<EmployerOrganizations />} />
                    <Route path="/employer-jobs" element={<EmployerJobs />} />
                    <Route path="/employer-recruitment" element={<EmployerRecruitment />} />

                    <Route path="*" element={<NotFound />} />

                </Route>
                </Route>
                <Route element={<ProtectedRoute role="admin" />}>
                    <Route path="/admin" element={<MainLayout />}>
                        <Route index element={<AdminDashboard />} />
                    </Route>
                </Route>

            </Routes></Suspense>
        </BrowserRouter>
    );
}
