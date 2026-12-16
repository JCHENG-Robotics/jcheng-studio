// Domain response types for the Studio API; re-exported by ../types.ts.
export type StudioActor = { name: string; role: "manager" | "reviewer" | "collector" };

export interface AuthStatus {
  unified?: boolean;
  actor?: StudioActor | null;
  required: boolean;
  authenticated: boolean;
  session_ttl_s?: number;
}

export interface BuildInfo {
  product: string;
  product_version: string;
  api_version: string;
  schema_version: number;
  backend_package_version: string;
  studio_commit: string;
  source: string;
  expected_contract_hash: string;
}

/** Device-first console (device category) ---------------------------------- */

export type DeviceStatus =
  | "available"
  | "read_only"
  | "simulated"
  | "degraded"
  | "not_configured"
  | "not_connected"
  | "planned"
  | "blocked"
  | "offline";

export interface DeviceCapabilityDefinition {
  id: string;
  title: string;
  description: string;
}

export interface DeviceBinding {
  kind: string;
  status: DeviceStatus;
  detail: string;
  note: string;
}

export interface DeviceFunction {
  id: string;
  title: string;
  route: string;
  capability: string;
  capability_title: string;
  access: "read" | "intent" | "offline" | "static";
  implementation: "available" | "planned";
  description: string;
  feature_id: string | null;
  phase: string | null;
  requires_gateway: boolean;
  status: DeviceStatus;
  detail: string;
}

export interface DeviceCapabilityDetail {
  id: string;
  title: string;
  description: string;
  status: DeviceStatus;
}

export interface DeviceFact {
  label: string;
  value: string;
}

export interface DeviceAccessory {
  id: string;
  display_name: string;
  note: string;
  profile_ref: string;
  profile_sha256: string | null;
}

export interface DeviceJointLimit {
  name: string;
  min_deg: number;
  max_deg: number;
  max_velocity_deg_s: number | null;
  verified: boolean;
  note: string;
}

export interface DevicePose {
  id: string;
  label: string;
  joints_deg: Record<string, number>;
  source: string;
  verified: boolean;
  note: string;
}

export interface DeviceEntry {
  id: string;
  display_name: string;
  vendor: string;
  model: string;
  category: string;
  platform_status: "frozen" | "experimental" | "planned";
  data_status: "measured" | "partial" | "unknown";
  summary: string;
  profile_ref: string;
  profile_sha256: string | null;
  profile_version: string | null;
  active: boolean;
  binding: DeviceBinding;
  capabilities: string[];
  capability_status: { status: DeviceStatus; detail: string };
  capability_details: DeviceCapabilityDetail[];
  facts: DeviceFact[];
  contexts: DeviceFact[];
  sources: string[];
  joints: DeviceJointLimit[];
  poses: DevicePose[];
  accessories: DeviceAccessory[];
  functions: DeviceFunction[];
  function_summary: Partial<Record<DeviceStatus, number>>;
}

export interface DeviceCatalogPayload {
  schema_version: number;
  generated_at: string;
  active_device_id: string;
  catalog_version: string;
  catalog_hash: string;
  source: string;
  capabilities: Record<string, DeviceCapabilityDefinition>;
  devices: DeviceEntry[];
  summary: Partial<Record<DeviceStatus, number>>;
}

export interface DeviceDetailPayload extends DeviceCatalogPayload {
  device: DeviceEntry;
}

export interface ConsoleEntry {
  device_id: string;
  mode: "mock" | "hardware";
  capture: boolean;
  gateway_v1: boolean;
  piper_replay: boolean;
  legacy_gateway: boolean;
  note: string;
  active: boolean;
}

export interface ConsoleCatalogPayload {
  schema_version: number;
  default_device: string;
  active_device_id: string;
  context: string;
  config_hash: string;
  consoles: ConsoleEntry[];
}

export interface ActiveDeviceResult {
  active_device_id: string;
  previous_device_id: string;
  context: string;
  console: ConsoleEntry;
}
