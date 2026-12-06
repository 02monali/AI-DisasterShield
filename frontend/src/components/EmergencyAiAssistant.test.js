import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { TextDecoder as NodeTextDecoder } from "util";
import { EmergencyAiAssistant } from "./EmergencyAiAssistant";

const mockApiRequest = jest.fn(() => Promise.resolve({ data: [] }));
const mockGetToken = jest.fn(() => Promise.resolve("isolated-token"));

jest.mock("@clerk/react", () => ({ useAuth: () => ({ getToken: mockGetToken }) }));
jest.mock("sonner", () => ({ toast: { error: jest.fn() } }));
jest.mock("../lib/api", () => ({ API: "https://isolated.invalid/api", apiRequest: (...args) => mockApiRequest(...args), messageFromError: () => "error" }));

test("aborts an active AI stream when the component unmounts", async () => {
  global.TextDecoder = NodeTextDecoder;
  mockApiRequest.mockResolvedValue({ data: [] });
  mockGetToken.mockResolvedValue("isolated-token");
  let capturedSignal;
  global.fetch = jest.fn((_url, options) => {
    capturedSignal = options.signal;
    return Promise.resolve({
    ok: true,
    body: {
      getReader: () => ({
        read: () => new Promise((_resolve, reject) => {
          options.signal.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })), { once: true });
        }),
      }),
    },
    });
  });

  const { unmount } = render(<EmergencyAiAssistant />);
  fireEvent.change(screen.getByTestId("emergency-ai-chat-input"), { target: { value: "Flood safety guidance" } });
  fireEvent.click(screen.getByTestId("emergency-ai-chat-send-btn"));
  await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(1));
  unmount();
  expect(capturedSignal.aborted).toBe(true);
});