import "@/App.css";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Show } from "@clerk/react";
import { Toaster } from "sonner";
import ClerkAuthProvider from "@/components/auth/ClerkAuthProvider";
import AdminCommandCenter from "@/pages/AdminCommandCenter";
import AuthPage from "@/pages/AuthPage";
import CitizenDashboard from "@/pages/CitizenDashboard";
import LandingPage from "@/pages/LandingPage";
import ReportPage from "@/pages/ReportPage";
import RescueDashboard from "@/pages/RescueDashboard";
import RoleGateway from "@/pages/RoleGateway";

const Protected = ({ children }) => <><Show when="signed-in">{children}</Show><Show when="signed-out"><Navigate to="/sign-in" replace /></Show></>;

function App() {
  return (
    <BrowserRouter>
      <ClerkAuthProvider>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/sign-in/*" element={<AuthPage mode="sign-in" />} />
          <Route path="/sign-up/*" element={<AuthPage mode="sign-up" />} />
          <Route path="/app" element={<Protected><RoleGateway /></Protected>} />
          <Route path="/citizen" element={<Protected><CitizenDashboard /></Protected>} />
          <Route path="/rescue" element={<Protected><RescueDashboard /></Protected>} />
          <Route path="/admin" element={<Protected><AdminCommandCenter /></Protected>} />
          <Route path="/report" element={<ReportPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        <Toaster theme="dark" richColors position="top-right" />
      </ClerkAuthProvider>
    </BrowserRouter>
  );
}

export default App;