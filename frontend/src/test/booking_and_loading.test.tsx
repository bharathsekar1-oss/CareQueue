import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "../i18n";
import { api } from "../services/api";
import { HospitalDetailPage } from "../pages/HospitalDetailPage";
import { FindCarePage } from "../pages/FindCarePage";
import { LoginPage } from "../pages/AuthPages";

// Mock HospitalMap to avoid maplibre-gl / Google Maps in jsdom
vi.mock("../components/HospitalMap", () => ({
  HospitalMap: () => <div data-testid="hospital-map" />,
}));

vi.mock("../contexts/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u1", email: "patient@demo.carequeue.local", full_name: "Demo Patient", role: "patient", hospital_id: null, preferred_language: "en" },
    loading: false,
    login: vi.fn(),
    register: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));

function renderWithProviders(ui: React.ReactElement, initialPath = "/") {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialPath]}>{ui}</MemoryRouter>
    </QueryClientProvider>
  );
}

// Reusable hospital detail mock data
const mockHospitalData = {
  id: "h1",
  name: "Apollo Hospitals, Greams Road",
  name_ta: null,
  slug: "apollo-hospitals-greams-road",
  facility_type: "hospital",
  onboarding_state: "ONBOARDED",
  live_queue_enabled: true,
  status_message: null,
  latitude: 13.0631,
  longitude: 80.2518,
  distance_km: null,
  distance_label: null,
  address_text: "21, Greams Lane, Chennai 600006",
  locality: "Greams Road",
  pincode: "600006",
  phone: null,
  website: null,
  opening_hours_raw: "Mo-Su 00:00-24:00",
  emergency_tag: "yes",
  operator_type: "private",
  specialties: ["general"],
  verification_status: "verified",
  is_demo: true,
  queue_is_simulated: true,
  join_request_count: 0,
  departments: [
    {
      id: "d1",
      name: "General Medicine",
      name_ta: null,
      code: "GEN",
      current_token_number: "GEN-003 (Sim)",
      waiting_count: 5,
      available_doctors: 2,
      avg_consultation_minutes: 12,
      queue_status: "OPEN",
      last_updated_at: new Date().toISOString(),
      is_simulated: true,
      estimated_wait: {
        estimated_wait_minutes: 30,
        wait_min: 24,
        wait_max: 36,
        method: "baseline",
        confidence_label: "Medium",
        is_estimate: true,
        note: "Estimate only",
        disclaimer: "Estimate only",
      },
    },
    {
      id: "d2",
      name: "Cardiology",
      name_ta: null,
      code: "CAR",
      current_token_number: null,
      waiting_count: 3,
      available_doctors: 1,
      avg_consultation_minutes: 18,
      queue_status: "OPEN",
      last_updated_at: new Date().toISOString(),
      is_simulated: true,
      estimated_wait: {
        estimated_wait_minutes: 54,
        wait_min: 44,
        wait_max: 64,
        method: "baseline",
        confidence_label: "Medium",
        is_estimate: true,
        note: "Estimate only",
        disclaimer: "Estimate only",
      },
    },
  ],
  doctors: [
    {
      id: "doc1",
      full_name: "Dr. Arjun Sundaram (Demo)",
      specialization: "General Medicine",
      availability_status: "AVAILABLE",
      is_available: true,
      status_reason: null,
      department_ids: ["d1"],
    },
  ],
};

describe("CareQueue Booking Confirmation, Error & Retry, and Demo Mode", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("opens confirmation modal instead of generating token immediately on HospitalDetailPage", async () => {
    const getSpy = vi.spyOn(api, "get").mockResolvedValue({ data: mockHospitalData });
    const postSpy = vi.spyOn(api, "post").mockResolvedValue({ data: { id: "tok-1" } });

    renderWithProviders(
      <Routes>
        <Route path="/hospitals/:id" element={<HospitalDetailPage />} />
        <Route path="/tokens/:id" element={<div>Token Tracker Page</div>} />
      </Routes>,
      "/hospitals/h1"
    );

    await screen.findByText("Apollo Hospitals, Greams Road");
    expect(getSpy).toHaveBeenCalledTimes(1);
    expect(postSpy).not.toHaveBeenCalled();

    // Clicking Book token opens confirmation modal without calling POST yet
    fireEvent.click(screen.getByRole("button", { name: /Book token \(GEN\)/i }));
    expect(await screen.findByText("Confirm Token Booking")).toBeInTheDocument();
    expect(postSpy).not.toHaveBeenCalled();

    // Confirming submits POST /queues/tokens
    fireEvent.click(screen.getByRole("button", { name: /Confirm & Generate Token/i }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/queues/tokens",
        expect.objectContaining({ hospital_id: "h1", department_id: "d1" })
      );
    });
  });

  it("shows existing booking info when 409 ACTIVE_BOOKING_EXISTS returned", async () => {
    vi.spyOn(api, "get").mockResolvedValue({ data: mockHospitalData });

    // Mock axios 409 with structured error
    const { default: axios } = await import("axios");
    const axiosError = new axios.AxiosError(
      "Conflict",
      "ERR_BAD_REQUEST",
      undefined,
      undefined,
      {
        status: 409,
        data: {
          detail: {
            error_code: "ACTIVE_BOOKING_EXISTS",
            message: "You already have an active token (GEN-001) at Apollo Hospitals, Greams Road today.",
            existing_booking: {
              token_id: "existing-tok-id-1234",
              token_number: "GEN-001",
              department_name: "General Medicine",
              status: "BOOKED",
              created_at: new Date().toISOString(),
            },
          },
        },
        statusText: "Conflict",
        headers: {},
        config: { headers: {} as never },
      } as never
    );
    vi.spyOn(api, "post").mockRejectedValue(axiosError);

    renderWithProviders(
      <Routes>
        <Route path="/hospitals/:id" element={<HospitalDetailPage />} />
        <Route path="/tokens/:id" element={<div>Token Tracker</div>} />
      </Routes>,
      "/hospitals/h1"
    );

    await screen.findByText("Apollo Hospitals, Greams Road");
    fireEvent.click(screen.getByRole("button", { name: /Book token \(GEN\)/i }));
    await screen.findByText("Confirm Token Booking");

    fireEvent.click(screen.getByRole("button", { name: /Confirm & Generate Token/i }));

    // After 409, should show existing booking info
    await waitFor(() => {
      expect(screen.queryAllByText(/GEN-001/).length).toBeGreaterThan(0);
    });
    // "View My Token" link should appear
    await waitFor(() => {
      expect(screen.queryAllByText(/View My.*Token/i).length).toBeGreaterThan(0);
    });
  });

  it("shows clear error and retry button when FindCarePage API fails", async () => {
    vi.spyOn(api, "get").mockRejectedValue(new Error("Network Error"));
    renderWithProviders(<FindCarePage />, "/find-care");

    expect(await screen.findByText("Could not load nearby hospitals.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Retry/i })).toBeInTheDocument();
  });

  it("provides Demo Patient quick-fill on LoginPage", () => {
    renderWithProviders(<LoginPage />, "/login");
    fireEvent.click(screen.getByRole("button", { name: /Use Demo Patient Credentials/i }));
    expect((screen.getByLabelText(/Email/i) as HTMLInputElement).value).toBe("patient@demo.carequeue.local");
  });

  it("renders CareQueue Directory tab by default on FindCarePage", async () => {
    vi.spyOn(api, "get").mockImplementation((url: string) => {
      if (url.includes("localities")) return Promise.resolve({ data: { localities: ["Adyar", "Velachery"], pincodes: [] } });
      if (url.includes("nearby")) return Promise.resolve({ data: { hospitals: [], count: 0, empty_hint: "No hospitals matched your filters." } });
      return Promise.resolve({ data: {} });
    });

    renderWithProviders(<FindCarePage />, "/find-care");

    // Both tabs should be visible
    expect(await screen.findByRole("button", { name: /CareQueue Directory/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Discover Nearby/i })).toBeInTheDocument();

    // Default tab is CareQueue Directory – map should render
    expect(screen.getByTestId("hospital-map")).toBeInTheDocument();
  });

  it("switches to Discover Nearby tab and shows Google Maps hint when no location", async () => {
    vi.spyOn(api, "get").mockImplementation((url: string) => {
      if (url.includes("localities")) return Promise.resolve({ data: { localities: [], pincodes: [] } });
      if (url.includes("nearby")) return Promise.resolve({ data: { hospitals: [], count: 0 } });
      return Promise.resolve({ data: {} });
    });

    renderWithProviders(<FindCarePage />, "/find-care");

    // Click Discover Nearby tab
    const discoverTab = await screen.findByRole("button", { name: /Discover Nearby/i });
    fireEvent.click(discoverTab);

    // Should show instruction to use current location
    await waitFor(() => {
      expect(screen.getByText(/Use your current location to discover real nearby facilities/i)).toBeInTheDocument();
    });
  });
});
