export type UserRole = "super_admin" | "hospital_admin" | "doctor" | "receptionist" | "patient";

export type OnboardingState = "DISCOVERED" | "CLAIMED" | "ONBOARDED";

export type TokenStatus =
  | "BOOKED"
  | "CHECKED_IN"
  | "WAITING"
  | "CALLED"
  | "IN_CONSULTATION"
  | "COMPLETED"
  | "CANCELLED"
  | "NO_SHOW";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  hospital_id: string | null;
  preferred_language: "en" | "ta";
  home_locality?: string | null;
}

export interface HospitalCard {
  id: string;
  name: string;
  name_ta: string | null;
  slug: string;
  facility_type: "hospital" | "clinic";
  onboarding_state: OnboardingState;
  live_queue_enabled: boolean;
  status_message: string | null;
  latitude: number | null;
  longitude: number | null;
  distance_km: number | null;
  distance_label: string | null;
  address_text: string | null;
  locality: string | null;
  pincode: string | null;
  phone: string | null;
  website: string | null;
  opening_hours_raw: string | null;
  emergency_tag: string | null;
  operator_type: string | null;
  specialties: string[];
  data_source?: string;
  verification_status?: "verified" | "unverified" | string;
  is_demo?: boolean;
  queue_is_simulated?: boolean;
  demo_label?: string | null;
  current_queue_length?: number | null;
  estimated_wait_minutes?: number | null;
  avg_consultation_minutes?: number | null;
  departments_count?: number;
  doctors_count?: number;
}

export interface WaitEstimate {
  estimated_wait_minutes: number;
  wait_min: number;
  wait_max: number;
  method: string;
  confidence_label: string;
  is_estimate: boolean;
  note: string;
  disclaimer: string;
}

export interface DepartmentSummary {
  id: string;
  name: string;
  name_ta: string | null;
  code: string;
  current_token_number?: string | null;
  waiting_count: number;
  real_waiting_count?: number;
  available_doctors: number;
  avg_consultation_minutes?: number;
  queue_status?: "OPEN" | "BUSY" | "PAUSED" | "CLOSED" | string;
  last_updated_at?: string;
  is_simulated?: boolean;
  estimated_wait: WaitEstimate;
}

export interface QueueTokenView {
  id: string;
  hospital_id: string;
  hospital_name?: string | null;
  hospital_address?: string | null;
  department_id: string;
  department_name?: string | null;
  patient_id: string;
  patient_name?: string;
  patient_code?: string;
  doctor_id?: string | null;
  doctor_name?: string | null;
  token_number: string;
  token_date: string;
  sequence_number: number;
  status: TokenStatus;
  priority_level: "NORMAL" | "EMERGENCY";
  priority_note?: string;
  queue_position: number | null;
  patients_ahead: number | null;
  estimated_wait_minutes: number | null;
  estimated_wait_min: number | null;
  estimated_wait_max: number | null;
  prediction_method: string | null;
  is_estimate: boolean;
  is_demo?: boolean;
  can_cancel?: boolean;
  created_at?: string | null;
  checked_in_at?: string | null;
  last_updated_at: string;
}
