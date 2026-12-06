import { render, screen } from "@testing-library/react";
import RescueDashboard from "./RescueDashboard";

const mockApiRequest = jest.fn();

jest.mock("@clerk/react", () => ({ useAuth: () => ({ getToken: jest.fn() }) }));
jest.mock("sonner", () => ({ toast: { error: jest.fn(), success: jest.fn() } }));
jest.mock("../lib/api", () => ({ apiRequest: (...args) => mockApiRequest(...args), messageFromError: () => "error" }));
jest.mock("../components/AppShell", () => ({ AppShell: ({ children }) => <div>{children}</div> }));
jest.mock("../components/DashboardError", () => ({ DashboardError: () => <div data-testid="mock-dashboard-error" /> }));
jest.mock("../components/DisasterMap", () => ({ DisasterMap: () => <div /> }));
jest.mock("../components/SeverityBadge", () => ({ SeverityBadge: () => <span />, StatusBadge: () => <span /> }));
jest.mock("../components/EvidenceButton", () => ({ EvidenceButton: () => <button>Evidence</button> }));

test("renders zero-percent inventory when quantity is zero", async () => {
  mockApiRequest.mockImplementation((_token, _method, path) => {
    if (path === "/me") return Promise.resolve({ data: { name: "Rescue Test", role: "rescue" } });
    if (path === "/dashboard/rescue") return Promise.resolve({ data: { team: { name: "Test Team", status: "available", members: 3 }, incidents: [], resources: [{ id: "empty", name: "Empty stock", quantity: 0, available: 0, unit: "kits" }] } });
    if (path === "/map-data") return Promise.resolve({ data: { incidents: [], shelters: [], risks: [] } });
    return Promise.reject(new Error("unexpected request"));
  });
  render(<RescueDashboard />);
  expect(await screen.findByTestId("rescue-resource-percent-0")).toHaveTextContent("0%");
  expect(screen.queryByText("NaN%")).not.toBeInTheDocument();
});