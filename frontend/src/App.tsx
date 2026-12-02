import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider, useAuth } from "./contexts/AuthContext";
import { Layout } from "./components/Layout";
import { LandingPage } from "./pages/LandingPage";
import { FindCarePage } from "./pages/FindCarePage";
import { HospitalDetailPage } from "./pages/HospitalDetailPage";
import { TokenTrackerPage } from "./pages/TokenTrackerPage";
import { ProfilePrivacyPage, VisitsPage } from "./pages/VisitsProfilePage";
import { LoginPage, RegisterPage } from "./pages/AuthPages";
import { DoctorDashboardPage } from "./pages/DoctorDashboardPage";
import { ReceptionDashboardPage } from "./pages/ReceptionDashboardPage";
import { AdminDashboardPage } from "./pages/AdminDashboardPage";
import { SuperAdminPage } from "./pages/SuperAdminPage";
import { PublicDisplayPage } from "./pages/PublicDisplayPage";
import { DesignSystemPage } from "./pages/DesignSystemPage";
import type { UserRole } from "./types";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 5000,
    },
  },
});

const RequireRole: React.FC<{ roles?: UserRole[]; children: React.ReactNode }> = ({ roles, children }) => {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) return <Navigate to="/" replace />;
  return <>{children}</>;
};

export const App: React.FC = () => (
  <QueryClientProvider client={queryClient}>
    <AuthProvider>
      <BrowserRouter>
        <Layout>
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/find-care" element={<FindCarePage />} />
            <Route path="/hospitals/:id" element={<HospitalDetailPage />} />
            <Route path="/tokens/:id" element={<RequireRole><TokenTrackerPage /></RequireRole>} />
            <Route path="/dashboard" element={<RequireRole><VisitsPage /></RequireRole>} />
            <Route path="/visits" element={<RequireRole><VisitsPage /></RequireRole>} />
            <Route path="/profile" element={<RequireRole><ProfilePrivacyPage /></RequireRole>} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/doctor" element={<RequireRole roles={["doctor", "hospital_admin"]}><DoctorDashboardPage /></RequireRole>} />
            <Route path="/reception" element={<RequireRole roles={["receptionist", "hospital_admin"]}><ReceptionDashboardPage /></RequireRole>} />
            <Route path="/admin" element={<RequireRole roles={["hospital_admin", "super_admin"]}><AdminDashboardPage /></RequireRole>} />
            <Route path="/super-admin" element={<RequireRole roles={["super_admin"]}><SuperAdminPage /></RequireRole>} />
            <Route path="/display/:hospitalId" element={<PublicDisplayPage />} />
            <Route path="/design-system" element={<DesignSystemPage />} />
          </Routes>
        </Layout>
      </BrowserRouter>
    </AuthProvider>
  </QueryClientProvider>
);

export default App;
