import { render, screen } from "@testing-library/react";
import CitizenDashboard from "./CitizenDashboard";

const mockApiRequest = jest.fn();

jest.mock("@clerk/react", () => ({ useAuth: () => ({ getToken: jest.fn() }) }));
jest.mock("sonner", () => ({ toast: { error: jest.fn(), success: jest.fn() } }));
jest.mock("../lib/api", () => ({ apiRequest: (...args) => mockApiRequest(...args), messageFromError: () => "error" }));
jest.mock("../components/AppShell", () => ({ AppShell: ({ children }) => <div>{children}</div> }));
jest.mock("../components/DashboardError", () => ({ DashboardError: () => <div data-testid="mock-dashboard-error" /> }));
jest.mock("../components/DisasterMap", () => ({ DisasterMap: () => <div data-testid="mock-map" /> }));
jest.mock("../components/EmergencyAiAssistant", () => ({ EmergencyAiAssistant: () => <div data-testid="mock-assistant" /> }));
jest.mock("../components/EmergencyReportForm", () => ({ EmergencyReportForm: () => <div /> }));
jest.mock("../components/RiskGauge", () => ({ RiskGauge: () => <div /> }));
jest.mock("../components/SeverityBadge", () => ({ SeverityBadge: () => <span />, StatusBadge: () => <span /> }));
jest.mock("../components/EvidenceButton", () => ({ EvidenceButton: () => <button>Evidence</button> }));

test("renders degraded demo weather and risk states without crashing", async () => {
  mockApiRequest.mockImplementation((_token, _method, path) => {
    if (path === "/me") return Promise.resolve({ data: { name: "Citizen Test", role: "citizen" } });
    if (path === "/dashboard/citizen") return Promise.resolve({ data: { weather: null, risk: null, shelters: [], my_reports: [], nearby_incidents: [] } });
    if (path === "/map-data") return Promise.resolve({ data: { incidents: [], shelters: [], risks: [] } });
    return Promise.reject(new Error("unexpected request"));
  });
  render(<CitizenDashboard />);
  expect(await screen.findByTestId("demo-weather-unavailable")).toBeVisible();
  expect(screen.getByTestId("risk-assessment-unavailable")).toBeVisible();
  expect(screen.getByTestId("citizen-dashboard-title")).toHaveTextContent("Citizen");
});