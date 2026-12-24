export const COUNTRY_PHONE_OPTIONS = [
  { name: "India", dialCode: "+91", flag: "🇮🇳" },
  { name: "United States", dialCode: "+1", flag: "🇺🇸" },
  { name: "United Kingdom", dialCode: "+44", flag: "🇬🇧" },
] as const;

export function formatPhoneForCountry(phone?: string | null, country?: string | null): string {
  if (!phone) return "";
  const raw = phone.trim();
  if (raw.startsWith("+")) return raw;
  const digits = raw.replace(/\D/g, "");
  const countryKey = (country || "").trim().toLowerCase();
  const match =
    COUNTRY_PHONE_OPTIONS.find((option) => option.name.toLowerCase() === countryKey) ||
    (countryKey === "uk" || countryKey === "great britain"
      ? COUNTRY_PHONE_OPTIONS[2]
      : countryKey === "usa" || countryKey === "us"
        ? COUNTRY_PHONE_OPTIONS[1]
        : countryKey === "india" || countryKey === "in"
          ? COUNTRY_PHONE_OPTIONS[0]
          : undefined);
  if (!match || !digits) return raw;
  const codeDigits = match.dialCode.slice(1);
  const national = digits.startsWith(codeDigits) ? digits.slice(codeDigits.length) : digits.slice(-10);
  return `${match.flag} ${match.dialCode} ${national}`;
}

export function buildWhatsAppUrl(phone?: string | null): string | null {
  if (!phone) return null;
  const digits = phone.replace(/\D/g, "");
  if (digits.length < 8) return null;
  return `https://wa.me/${digits}`;
}
