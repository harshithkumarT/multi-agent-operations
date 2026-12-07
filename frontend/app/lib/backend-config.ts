import "server-only";

// Names of server-side variables the console needs and does not have.
// Checked once in the root layout so a misconfigured deployment explains
// itself instead of failing every page with a generic error.
export function missingBackendConfig(): string[] {
  return ["BACKEND_URL", "BACKEND_API_KEY"].filter((name) => !process.env[name]);
}
