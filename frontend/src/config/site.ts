// Branding shown in page titles and headers. Override at build time with
// VITE_CLINIC_NAME / VITE_ASSISTANT_NAME.
export const SITE = {
  clinicName: (import.meta.env.VITE_CLINIC_NAME as string | undefined) || "Demo Aesthetic Clinic",
  assistantName: (import.meta.env.VITE_ASSISTANT_NAME as string | undefined) || "Mali",
} as const;
